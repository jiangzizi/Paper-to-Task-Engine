# Data Sources

Where to find computational-science dissertations from 1970–1990 that still have
a usable PDF. Ordered by usefulness for this skill, not by prestige.

Every entry states: what it holds, how to query it, whether the 1970–1990 band is
actually represented, and what the failure mode is. Sources marked
**[verified]** were exercised during the writing of this skill and returned data;
**[unverified]** means the URL is stable and well known but was not exercised
here (blocked, rate-limited, or paywalled at the time).

**The central constraint.** For this era, most holdings are scans. What matters
is not whether the PDF exists but whether it has a text layer. See
*Text-layer triage* at the end — it is the single step that decides whether a
candidate is workable.

---

## 1. OSTI (US DOE Office of Science and Technology Information) — best starting point

**What it holds.** US Department of Energy and predecessor-agency technical
reports, and a large mass of **US university theses and dissertations** from the
1940s onward, because DOE-funded graduate work was reported as technical
reports. This is the highest-yield source for 1970–1990 *computational* work:
numerical methods, reactor physics, fluid dynamics, plasma, materials,
geosciences, and early scientific computing.

**Query.** JSON REST API, no key:

```bash
curl -s -G "https://www.osti.gov/api/v1/records" \
  --data-urlencode "q=finite element" \
  --data-urlencode "product_type=Thesis/Dissertation" \
  --data-urlencode "publication_date_start=01/01/1970" \
  --data-urlencode "publication_date_end=12/31/1990" \
  --data-urlencode "rows=50"
```

`product_type=Thesis/Dissertation` is the filter that matters; without it the
date-range query returns reports and journal articles. Verified working:
returns 1988–1989 dissertations across groundwater modelling, power-converter
simulation, and concurrent-systems design.

**Record fields.** `osti_id`, `title`, `authors`, `publication_date`,
`product_type`, `description`, `subjects`, `research_orgs`, `sponsor_orgs`,
`links`, `report_number`, `doi`.

**Getting the PDF.** `https://www.osti.gov/servlets/purl/<osti_id>`. Not every
record has full text; older ones frequently do not. Check the `links` array for a
fulltext relation rather than assuming.

**Failure mode.** OSTI records for this era often carry **no link to a PDF at
all** — the work was distributed as microfiche. A record with only a `citation`
link must be hunted down through the university library instead. Budget
roughly one workable PDF per several interesting records.

---

## 2. OpenAlex — the best discovery index for this era

**What it holds.** ~250M scholarly works with type, year, and open-access
metadata, aggregated from Crossref, PubMed, institutional repositories, and
university thesis collections. It indexes **dissertations as a first-class
type**, including MIT, Caltech, and many Brazilian, French, and Dutch
institutional repositories.

**Query.** No key required; a `mailto` improves politeness but does not raise
limits. A free API key raises the daily budget if you are making many calls.

```bash
curl -s "https://api.openalex.org/works?\
filter=type:dissertation,publication_year:1985,open_access.is_oa:true&\
per-page=50&select=id,display_name,best_oa_location,locations"
```

Year-range form: `publication_year:1970-1990` is not valid; iterate years, or use
`from_publication_date` / `to_publication_date`. Verified working — a 1985 query
returned MIT dissertations with direct DSpace PDF URLs.

**Getting the PDF.** `best_oa_location.pdf_url` when present; otherwise walk
`locations[].pdf_url`. Many records for this era resolve to
`dspace.mit.edu/bitstreams/<uuid>/download`.

**Failure mode — the big one.** `open_access.is_oa: true` does **not** imply a
PDF URL. In a sample of 1975 and 1980 dissertations, roughly one in five had a
populated `pdf_url`; the rest were OA records with no digitized file. Always
filter on `best_oa_location.pdf_url:!null` *before* spending time on a candidate:

```bash
filter=type:dissertation,publication_year:1985,best_oa_location.pdf_url:!null
```

**Rate limits.** Unauthenticated use shares a small daily budget across the whole
IP. It is easy to exhaust. Back off on 429, and cache every response to disk.

**Content restriction.** OpenAlex carries abstracts, not full text. Do not
assume it can answer C5 or C8 — those need the PDF.

---

## 3. Internet Archive — best OCR coverage for old scans

**What it holds.** Millions of digitized books, including a large
"dissertations" collection and many university theses digitized from microfilm.
Crucially, archive.org **runs OCR itself** and exposes the result, so the text
layer problem is solved for anything in its holdings.

**Search.**

```bash
curl -s "https://archive.org/advancedsearch.php?\
q=mediatype%3Atexts+AND+year%3A%5B1970+TO+1990%5D+AND+dissertation&\
fl%5B%5D=identifier&fl%5B%5D=year&fl%5B%5D=title&rows=50&output=json"
```

Verified working — returns 42k+ hits for the dissertation-term query in this
band, with plausible titles (e.g. *Thermodynamics of groups III-V and II-VI
compounds*, 1985).

**Getting text and PDF.**

```bash
# metadata, including the file list
curl -s "https://archive.org/metadata/<identifier>" | jq '.files[]|.name'

# OCR text — usually the fastest path to full text
curl -sL "https://archive.org/download/<identifier>/<identifier>_djvu.txt"

# the PDF itself
curl -sL "https://archive.org/download/<identifier>/<identifier>.pdf"
```

Verified: a 1985 thermodynamics thesis returned a 12 MB PDF and a 425 KB
`_djvu.txt` with ~63k words and 704 equation numbers, at usable OCR quality.

**Failure mode.** IDs are unstable-looking (`thermodynamicsof00chan`) and search
mixes in irrelevant holdings — CIA reading-room scans and non-thesis reports
turned up under the `dissertation` term. The `year` field is the publication year
of the scanned edition, which for a thesis is usually right but not guaranteed
(thesis year vs. microfilm year). Confirm the year from the title page.

**Also useful:** items in the `dissertations` collection often have a
`<identifier>_djvu.xml` with per-word bounding boxes, which lets you attribute
numbers to pages — useful for the page-citation counts in C4.

---

## 4. MIT DSpace — best single-institution source for computational work

**What it holds.** MIT theses back to the 19th century, with a strong
20th-century computational and engineering collection. For 1970–1990 this is
probably the single richest institution for the *kind* of paper this skill wants:
numerical analysis, CFD, optimization, control, computer architecture, VLSI
complexity theory.

**Query.** DSpace 7 REST API, no key:

```bash
curl -s "https://dspace.mit.edu/server/api/discover/search/objects?\
query=finite+element&size=50"
```

The response is under `searchResult._embedded.objects[]`, not the top-level
`_embedded` — this trips people up. Each object's metadata is at
`indexableObject.metadata`, with fields like `dc.title`,
`dc.contributor.author`, `dc.date.issued`.

**Getting the PDF.** Resolve the bitstream:
`https://dspace.mit.edu/bitstreams/<uuid>/download`. These URLs are what OpenAlex
returns as `pdf_url`, so in practice you will arrive here from OpenAlex rather
than querying DSpace directly.

**Failure mode.** Aggressive rate limiting — a handful of rapid downloads returns
HTTP 429 with an HTML body. Sleep 30–60 s between downloads, and check
`content_type` before parsing: a 429 body saved as `.pdf` fails confusingly.
Undergraduate and master's theses are mixed in with doctoral ones; filter on
`dc.type` = `Thesis` with a doctoral degree field.

---

## 5. Caltech CODA (CaltechAUTHORS / CaltechTHESIS)

**What it holds.** Caltech doctoral theses and preprints, with a strong
1940s–1990s physics, aeronautics, and applied-math collection.

**Query.** InvenioRDM REST:

```bash
curl -s "https://authors.library.caltech.edu/api/records?q=thesis&size=25"
```

Verified working — returns `hits.total` and `hits.hits[].metadata.title`. Thesis
records live in the separate CaltechTHESIS deposit and are cross-linked.

**Getting the PDF.** `hits.hits[].files.entries[].key`, then
`https://authors.library.caltech.edu/records/<id>/files/<key>`.

**Failure mode.** Small corpus (hundreds rather than thousands in the target
band), and full-text availability is uneven for the oldest items.

---

## 6. theses.fr (France)

**What it holds.** The French national doctoral thesis registry, and a large
digitized back-catalogue, including 1970s–1980s theses in numerical analysis,
mechanics, and applied mathematics (often in French — see the language note
below).

**Query.**

```bash
curl -s "https://theses.fr/api/v1/theses/recherche/?q=elements+finis"
```

Verified reachable. Response is JSON with `theses[]`, each carrying `titre`,
`auteur`, `dateSoutenance`, and `nnt`.

**Getting the PDF.** Many but not all have a digitized PDF; follow the record's
file link. Coverage of the 1970–1990 band is real but sparser than MIT's.

---

## 7. OpenAIRE

**What it holds.** A European aggregator over institutional repositories, with
publication-type filters that include theses. Useful as a *cross-institution*
sweep when MIT and Caltech are exhausted.

**Query.**

```bash
curl -s "https://api.openaire.eu/search/publications?title=thesis&size=50&format=json"
```

Verified working (returns `response.header.total`). For thesis-only search, add
`type=6` (the OpenAIRE typedef for doctoral thesis) and a date range.

**Failure mode.** Metadata quality is uneven and the JSON is deeply nested.
Treat it as a discovery layer and resolve the PDF from the home repository.

---

## 8. HathiTrust, Library of Congress, ProQuest, DTIC — access-limited

These hold enormous amounts of exactly the right material and are **hostile to
automated retrieval**. Do not build the pipeline around them; use them by hand
when a specific known thesis must be obtained.

- **HathiTrust** — full-view only for public-domain works (pre-1929 in the US).
  1970s–1980s theses are in search-only view; useful for confirming a citation,
  not for downloading a PDF. **[unverified — automated access blocked]**
- **Library of Congress** — same story; `loc.gov/books/?q=...&fo=json` exists but
  returns 403 to unattended clients. **[unverified]**
- **ProQuest Dissertations & Theses** — the largest commercial index of exactly
  this material. Subscription only; the PDFs are licensed per-institution. Use
  through a university library if the user has one, and respect the license.
- **DTIC** — US defense technical reports and theses. Web front end is
  JavaScript-driven and returns nothing to plain HTTP clients. Use the
  `apps.dtic.mil` search UI interactively.
- **EThOS** (UK) — took over from the old EThOS service; many records are
  metadata-only. Check the repository before assuming a PDF.
- **NDLTD** — the union catalogue of ETDs. Metadata-only for most pre-digital
  items, and the search endpoint returns 503 to unattended clients. Useful for
  confirming existence and year.

---

## Text-layer triage — do this before anything else

A scanned 1985 thesis is worthless to this pipeline if the PDF has no text layer
and no OCR. Run this on every candidate the moment it lands:

```bash
python3 scripts/probe_pdf.py --pdf paper.pdf --json
```

Read `text_quality` and `chars_per_page`:

| Situation | Signal | Action |
|---|---|---|
| Native text | `chars_per_page` > 1500, `mojibake_ratio` < 0.05 | Use it |
| OCR text, clean | `chars_per_page` > 1200, `mojibake_ratio` < 0.10 | Use it, spot-check numbers |
| OCR text, dirty | `chars_per_page` 400–1200 | Usable for prose; verify every number by eye |
| Image-only | `chars_per_page` < 200 | Reject, or run OCR yourself |
| Encrypted / broken | parse error | Reject |

**Never** trust an OCR'd number without checking it against the printed page.
OCR reliably mangles `1`/`l`, `0`/`O`, `5`/`S`, subscripts, and decimal points.
A task built on a wrong stopping tolerance is worse than no task.

### Running OCR yourself

If the text layer is missing and the paper is worth the effort:

```bash
# tesseract, per page, from rendered images
pdftoppm -r 300 -gray paper.pdf page          # poppler-utils
for f in page-*.pgm; do tesseract "$f" "${f%.pgm}" -l eng; done
```

`ocrmypdf --skip-text paper.pdf paper-ocr.pdf` does this in one step and keeps
the original pages. Neither tool was present in the environment this skill was
written in; check availability before promising it.

---

## Language note

A meaningful share of 1970–1990 computational theses are **not in English** —
notably French (theses.fr), German, Dutch, and Scandinavian theses. The
mathematics and the tables survive translation; the prose does not. This skill
assumes English-language sources so that downstream task instructions can be
written without a translation step. If a non-English thesis is otherwise
excellent, record it, and note the language as a caveat in the report rather
than silently dropping it.

---

## Access etiquette

- Put a real contact address in `mailto`/`User-Agent` wherever an API supports
  it. `test@example.com` is rejected by Unpaywall.
- Cache every API response and every PDF to disk. Re-querying costs rate budget
  and, for OSTI and MIT, risks throttling.
- Respect `robots.txt` and any HTTP 429. Back off; do not rotate identity to get
  around a limit.
- Do not scrape ProQuest or HathiTrust content that their licenses restrict.
- Record the URL, access date, and (for anything that may be withdrawn) the
  SHA-256 of each downloaded PDF in `report.md`. Sources move; a citation without
  a hash cannot be audited later.
