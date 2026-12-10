---
name: select-research-paper
description: Find, download, and screen 1970-1990 doctoral dissertations for
  building high-difficulty Terminal-Bench Science tasks. Use when the user wants
  to source or curate source papers for computational benchmark tasks, screen a
  corpus of theses against the nine-criterion hardness standard, or asks for
  papers/a subdiscipline report. Requires a subdiscipline; asks for one if not given.
---

# Select Research Paper

Build a screened corpus of 1970–1990 doctoral dissertations that are hard,
self-contained, and computable enough to become Terminal-Bench Science tasks.

The output is always two things together:

```
papers/<subdiscipline>/report.md      # per-paper scorecards, verdicts, provenance
papers/<subdiscipline>/*.pdf          # the accepted papers themselves
```

A report without the PDFs is not deliverable — the PDFs are what a task author
reconstructs the problem from. A folder of PDFs without the report is not
deliverable either, because nothing records why each one was kept.

Read `references/resource.md` for where to look, and
`references/standard.md` for the nine criteria and how to measure them. Do not
work from memory of those two files — open them.

---

## Step 0 — Confirm the subdiscipline

**Do not start searching until you know the subdiscipline.** The corpus is
organized by subdiscipline, the search vocabulary depends on it, and a
multi-subdiscipline run produces a report nobody can act on.

If the user named one, use it verbatim as the directory name, lowercased and
hyphenated: `computational-fluid-dynamics`, `numerical-linear-algebra`,
`seismic-inversion`, `reactor-physics`.

If the user did **not** name one, ask, and offer concrete options grounded in
what this era and this standard actually supports well:

- numerical analysis / numerical linear algebra
- computational fluid dynamics / aerodynamics
- computational structural mechanics / finite elements
- reactor physics / neutron transport
- seismology / geophysical inversion
- atmospheric and ocean modelling
- computational chemistry / molecular dynamics
- optimization / operations research
- computer architecture / VLSI complexity
- image processing / tomography

Ask once, with the options, and wait. Do not guess, and do not start a broad
search across all of them to "see what comes up" — that burns rate limit on
papers that will be discarded when the subdiscipline narrows.

Also settle two things while you are asking, because they change the search:

1. **Target count.** How many accepted papers are wanted? Default: 10.
   If the answer is large (>25), say plainly that the screening is
   manual for C1, C2, C3, C6, and C9 and that the honest throughput is a few
   papers per hour of reading, then propose a staged plan.
2. **Downstream task style.** Single self-contained task per paper, or a paper
   can seed several tasks? Default: one task per paper. This affects only the
   "adaptation notes" column of the report, not admission.

---

## Step 1 — Establish the working directory

```bash
mkdir -p papers/<subdiscipline>/_raw      # downloads, before screening
mkdir -p papers/<subdiscipline>/_rejected # kept for audit, not shipped
```

`_raw/` holds every candidate PDF before a verdict. `_rejected/` holds the ones
that failed, so a later reviewer can check that the screen was not too harsh.
Accepted PDFs sit at the top level of `papers/<subdiscipline>/`. The underscore
prefix keeps staging directories out of the way when a task author lists the
folder.

Record the subdiscipline, target count, date, and the exact search queries in
the report header as you go. A search that cannot be reproduced is not a search.

---

## Step 2 — Candidate discovery

Work through `references/resource.md` in the order it gives. The short version:

1. **OSTI** with `product_type=Thesis/Dissertation` and a 1970–1990 date range.
   Highest yield for computational work.
2. **OpenAlex** filtered on `type:dissertation`, a year, and
   `best_oa_location.pdf_url:!null`. Fastest way to find a PDF that actually
   exists.
3. **Internet Archive**, which has OCR already done — the fallback when a scan
   has no text layer.
4. **MIT DSpace**, **Caltech**, **theses.fr** for institutional depth.

Keep a candidate list as a table with: id, title, author, year, institution,
source, PDF URL, and a one-line reason it looks promising. Do not download yet.

**Query design matters more than query volume.** Build the query from the
subdiscipline's own vocabulary as it was used *at the time*, not today's:

| Modern term | Period term to also search |
|---|---|
| computational fluid dynamics | finite difference, ADI method, MAC method, vortex methods |
| numerical linear algebra | matrix eigenvalue, Lanczos, Householder, Gaussian elimination |
| optimization | mathematical programming, nonlinear programming, simplex |
| computational chemistry | molecular orbital, SCF, CNDO, Hartree-Fock |
| finite element method | finite element, variational method, Rayleigh-Ritz |
| tomography | reconstruction from projections, Radon transform, convolution backprojection |

Anachronistic vocabulary is the most common reason a search returns nothing
from this era. Search both columns.

---

## Step 3 — Download and triage text layer

This is the step that kills most candidates, so do it before reading anything.

```bash
python3 scripts/probe_pdf.py --pdf papers/<sub>/_raw/<file>.pdf --json
```

For an archive.org scan, prefer the paged OCR XML — it is the only way to get
real page boundaries, which C4 needs:

```bash
curl -sL -o _raw/<id>_djvu.xml \
  "https://archive.org/download/<id>/<id>_djvu.xml"
python3 scripts/probe_pdf.py --pdf _raw/<id>.pdf --text _raw/<id>_djvu.xml
```

Use `_djvu.txt` only when the XML is unavailable, and note in the report that
page-level counts are missing. Read the `text quality` line:

| Verdict | Meaning | Action |
|---|---|---|
| `native` | real text layer | proceed |
| `ocr` | OCR text, clean enough | proceed, verify numbers by eye |
| `dirty-ocr` | OCR text with damage | proceed only if the numbers you need are legible |
| `sparse` / `image-only` | little or no text | OCR it yourself, or reject |

Never accept a number from an OCR'd page without comparing it to the printed
page. OCR mangles `1`/`l`, `0`/`O`, `5`/`S`, subscripts, and decimal points, and
a task built on a mistranscribed tolerance is worse than no task.

---

## Step 4 — Score against the standard

Open `references/standard.md` and work the nine criteria in order. Use the
script's output for the measurable ones, and read the paper for the rest.

```bash
python3 scripts/probe_pdf.py --pdf _raw/<file>.pdf --out _raw/<file>.probe.json
```

The script emits `threshold_hints` — a boolean per measurable threshold. Treat
every `true` as "not yet disproved", never as "passed". The criteria marked
HINT or READ in the standard are where papers actually die.

The highest-value reading targets, in order:

1. **The methods chapter** — C6 components, C3 algorithm steps and stopping
   criteria, and where the code block (C8) usually lives.
2. **The results chapter** — C2 result objects and C9's quantitative reference
   result.
3. **The parameters/conditions table** — C5's eight ranges-or-boundaries floor.
4. **The appendix** — C8's 30-line block, and C4's cross-section spread, are
   frequently decided here.

**Record page numbers for every count.** A scorecard cell that says
`equations = 41` without `pp. 22–58` is not auditable and will be rejected on
review. If a criterion is n/a (no time dependence for C3's initial conditions),
write `n/a`, not `0`.

Verdicts:
- **PASS** — all nine at or above threshold.
- **BORDERLINE** — within one countable unit of a threshold, or the reading and
  the script disagree in a way you cannot settle. Do not ship borderlines.
- **FAIL** — below threshold on any criterion. Record which one.

---

## Step 5 — Assemble the corpus

Accepted PDFs go to `papers/<subdiscipline>/<year>_<first-author-surname>_<slug>.pdf`.
Rename them; a folder of `download.pdf`, `5547233.pdf`, `thermodynamicsof00chan.pdf`
is unusable six months later.

Rejected PDFs move to `_rejected/` with the reason in the report. Deleted
candidates leave no audit trail and make it impossible to answer "did you
consider the obvious one?".

Then check you actually met the target:

```bash
ls papers/<subdiscipline>/*.pdf | wc -l
```

If you came up short, do not lower the standard. Widen along one axis at a time
— another repository, a wider term list, a neighbouring subdiscipline — and say
in the report which axis you widened and why.

---

## Step 6 — Write report.md

One file, `papers/<subdiscipline>/report.md`. Structure:

```markdown
# <Subdiscipline> — 1970-1990 Dissertation Corpus

## Summary
- Subdiscipline, target count, accepted count, candidates screened, date
- Date range actually represented
- Repositories searched, with the exact queries
- Where the corpus is weak (era gaps, institution concentration, language)

## Selection standard
Link to references/standard.md and state the thresholds in one table.
Do not restate the whole standard.

## Accepted papers

### <year> <author> — <title>
- **File:** `1974_smith_finite-element-....pdf`
- **Source:** <repository>, <URL>, accessed <date>, sha256 `<hash>`
- **Language:** English
- **What it computes:** 2-3 sentences, in your own words, naming the
  objectives. This is the paragraph a task author reads first.
- **Scorecard:**

  | Criterion | Threshold | Measured | Source pages | Verdict |
  |---|---|---|---|---|
  | C1 | >= 3 objectives | 4 | pp. 3-5, 61 | PASS |
  | ... | | | | |

- **Adaptation notes:** which result objects would make good verifier
  checkpoints, which computation is cheap enough to re-run, what a task
  instruction would have to state that the paper leaves implicit.

## Rejected candidates
| Paper | Source | Failed on | Measured | Note |
|---|---|---|---|---|
| ... | ... | C8 code block | 12 lines | otherwise strong |

## Gaps and next steps
What would be worth searching next, and what is known to be missing.
```

The **Adaptation notes** section is not optional filler. It is the difference
between a corpus and a bibliography. Name the specific objects — "Table 4.2's
five reported eigenvalues", "the convergence history in Fig. 6.1" — not "the
results could be used".

---

## Rules that do not bend

1. **No subdiscipline, no search.** Ask first.
2. **Do not invent measurements.** If you did not open the page, do not write a
   number. An estimate is labelled `est.` and does not decide a verdict.
3. **Do not silently relax a threshold to hit a target count.** If the corpus is
   short, the report says so.
4. **Every PDF gets a sha256 and an access date** in the report. Sources move.
5. **Verify a sample of OCR'd numbers against the rendered page.** Say how many
   you checked.
6. **Respect rate limits and licenses.** Back off on 429; do not use ProQuest or
   HathiTrust content outside its license.
7. **Deliver both artefacts.** `report.md` and the PDFs, in the same directory
   tree.

## Scripts

`scripts/probe_pdf.py` — measures text quality and the countable criteria,
emits JSON. It is a measurement tool, not a judge: it never returns a verdict,
and `threshold_hints` are hints.

```bash
python3 scripts/probe_pdf.py --pdf a.pdf --pdf b.pdf --json
python3 scripts/probe_pdf.py --pdf scan.pdf --text scan_djvu.xml
```

Dependencies: `pypdf` (required), `PyMuPDF` (optional, better extraction). Neither
is guaranteed present — check before relying on them:

```bash
python3 -c "import pypdf; print(pypdf.__version__)"
```
