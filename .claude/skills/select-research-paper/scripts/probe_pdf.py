#!/usr/bin/env python3
"""Measure how well a PDF satisfies the selection standard.

Emits objective counts for the criteria that a text layer can decide (C4, C5,
C7, C8) and hint counts for the rest. Never claims a paper passes: the report
it prints is input to a human verdict, not a verdict.

Usage:
    python3 probe_pdf.py --pdf paper.pdf --json
    python3 probe_pdf.py --pdf paper.pdf --text paper_djvu.txt --json
    python3 probe_pdf.py --pdf a.pdf --pdf b.pdf --json

Exit code is 0 when the PDF parsed, 1 when it did not. It does not exit non-zero
for failing thresholds -- that is a judgement, not an error.
"""

import argparse
import hashlib
import json
import os
import re
import statistics
import sys

# ---------------------------------------------------------------------------
# text extraction
# ---------------------------------------------------------------------------


def extract_pymupdf(path):
    import fitz  # PyMuPDF

    doc = fitz.open(path)
    pages = [page.get_text("text") or "" for page in doc]
    meta = dict(doc.metadata or {})
    n = doc.page_count
    doc.close()
    return pages, meta, n


def extract_pypdf(path):
    import pypdf

    reader = pypdf.PdfReader(path)
    pages = [(p.extract_text() or "") for p in reader.pages]
    return pages, {}, len(pages)


def load_djvu_xml(path):
    """Parse archive.org `_djvu.xml` into one text block per scanned page.

    Each `<OBJECT>` is one page. Words inside `<LINE>` are space-joined;
    `<IGNORE>` blocks and anything outside HIDDENTEXT are skipped. This is the
    only reliable way to get real page boundaries for an archive.org scan,
    because `_djvu.txt` carries no page delimiters.
    """
    import xml.etree.ElementTree as ET

    tree = ET.parse(path)
    pages = []
    for obj in tree.iter("OBJECT"):
        lines = []
        for hidden in obj.iter("HIDDENTEXT"):
            for line in hidden.iter("LINE"):
                words = [(w.text or "") for w in line.iter("WORD")]
                if words:
                    lines.append(" ".join(words))
        pages.append("\n".join(lines))
    return pages


def load_text_file(path):
    """Split extracted text into page-like units.

    archive.org `_djvu.txt` usually has no page delimiters at all, so a naive
    split fabricates thousands of tiny "pages" and poisons every per-page
    statistic. Only split on delimiters that actually exist; otherwise return a
    single block and let the caller decide what it can honestly count.
    """
    if path.lower().endswith(".xml"):
        pages = load_djvu_xml(path)
        if pages:
            return pages, {}, None, True

    with open(path, "r", encoding="utf-8", errors="replace") as fh:
        raw = fh.read()

    if "\f" in raw:
        parts = raw.split("\f")
        return [p for p in parts if p.strip()], {}, None, True

    # Some OCR pipelines emit a run of blank lines between pages. Accept that
    # only if the resulting units look like pages rather than paragraphs.
    parts = [p for p in raw.split("\n\n\n") if p.strip()]
    if len(parts) >= 10 and statistics.median(len(p) for p in parts) > 800:
        return parts, {}, None, True

    return [raw], {}, None, False


def get_pages(pdf_path, text_path):
    errors = []
    if text_path:
        pages, meta, n, paged = load_text_file(text_path)
        return pages, meta, n, "text", paged
    for name, fn in (("pymupdf", extract_pymupdf), ("pypdf", extract_pypdf)):
        try:
            pages, meta, n = fn(pdf_path)
            return pages, meta, n, name, True
        except Exception as exc:  # noqa: BLE001 - we want the reason, whatever it is
            errors.append(f"{name}: {type(exc).__name__}: {exc}")
    raise RuntimeError("; ".join(errors) or "no extractor available")


# ---------------------------------------------------------------------------
# text quality
# ---------------------------------------------------------------------------

WORD_RE = re.compile(r"[A-Za-z]{2,}")
MOJIBAKE_RE = re.compile(r"[�À-ÿ一-鿿]{1}")
# letters glued to digits or punctuation at unnatural rates indicate OCR damage
GLUED_RE = re.compile(r"[a-z]{2,}[0-9]{2,}|[0-9]{2,}[a-z]{2,}")


def text_quality(pages):
    total_chars = sum(len(p) for p in pages)
    non_empty = [p for p in pages if len(p.strip()) > 50]
    cpp = total_chars / len(pages) if pages else 0

    sample = " ".join(pages)
    moji = len(MOJIBAKE_RE.findall(sample))
    ratio = moji / len(sample) if sample else 1.0
    glued = len(GLUED_RE.findall(sample))

    if cpp < 200:
        verdict = "image-only"
    elif cpp < 800:
        verdict = "sparse"
    elif ratio > 0.10:
        verdict = "dirty-ocr"
    elif ratio > 0.05:
        verdict = "ocr"
    else:
        verdict = "native"

    return {
        "total_pages": len(pages),
        "pages_with_text": len(non_empty),
        "chars_per_page": round(cpp, 1),
        "mojibake_ratio": round(ratio, 4),
        "glued_token_count": glued,
        "verdict": verdict,
        "usable": cpp >= 800 and ratio <= 0.10,
    }


# ---------------------------------------------------------------------------
# structural counts
# ---------------------------------------------------------------------------

SECTION_RE = re.compile(
    r"(?im)^[ \t]*(?:\d+(?:\.\d+)*|[IVXLC]+)\.?[ \t]+"
    r"(?:introduction|conclusion|summary|appendix|references|bibliography|"
    r"acknowledg|table of contents|list of figures|list of tables|"
    r"abstract|nomenclature|method|model|result|discussion|"
    r"experiment|theory|derivation|formulation|numerical)"
)
APPENDIX_RE = re.compile(r"(?im)^[ \t]*(?:appendix|annex)\b")
REFERENCE_RE = re.compile(r"(?im)^[ \t]*(?:references|bibliography|literature cited)\b")

# --- code detection -------------------------------------------------------
# Fixed-form FORTRAN is the dominant language in 1970-1990 computational
# theses. OCR mangles the keywords, so match shapes rather than exact words:
# "CONTINUE" may appear as "CONTl~.,.,.c", "CALL" as "[T&21&0". Requiring clean
# tokens here makes the detector measure scan quality instead of the paper,
# which is exactly the mistake that produced a false 0-for-109 result.
FORTRAN_TOLERANT_RE = re.compile(
    r"(?i)(?:"
    r"\bCALL\b|"                                    # survived OCR intact
    r"\bC[AC]LL\b|"                                 # OCR: call/fall
    r"\bDO\s*[0-9IlO]{1,3}\b|"                      # DO 10 I=1,N
    # CONTINUE, and the OCR-damaged forms CONTIN<, CONTtN, CONTlr-,.,.c.
    # The bare prefix "CONT" must not be allowed to run to any word: it matches
    # "control" and "content", which is how a list of figures became a program
    # listing. Require a word boundary two characters in, or an explicitly
    # damaged continuation.
    r"\bCONT(?:IN\w{0,4}|[<lI1!~.,;:_-]\w{0,5})?\b|"
    r"\bSUBR\w{0,5}(?:OUT\w{0,4})?IN\w{0,3}\b|"     # SUBROUTINE
    r"\bRET\w{0,4}URN\b|"                           # RETURN
    r"\bFORM\w{0,4}AT\b|"                           # FORMAT
    r"\bCOMM\w{0,4}ON\b|"                           # COMMON
    r"\bGO\s*T?O\b|"                                # GO TO
    r"\bDIMENS\w{0,4}ON\b|"                         # DIMENSION
    r"\bEQ\w{0,3}UIV\w{0,4}\b|"                     # EQUIVALENCE
    r"\b[EI]ND\s*$|"                                # END
    # A labelled statement must carry statement syntax after the label --
    # an assignment, a call with arguments, or an operator. Requiring only
    # "a number then a word" matches every list-of-figures entry of the form
    # "3 Aug 0000 UTC", which turned a figure-caption TOC into a 152-line
    # "program listing" in Tremback 1990.
    r"^\s*[0-9OIl]{1,4}\s+(?=[A-Za-z]*\s*[=(]|[A-Z]{3,7}\s*[,=])"  # labelled statement
    r"\bIF\s*\([^)]{0,40}\)\s*[A-Z]{2,7}\b|"        # IF (...) GOTO
    r"^\s*[CcRr][\s.,;:_~^\-]"                      # comment card in column 1
    r")"
)
# A FORTRAN statement label in columns 1-5 is followed by an executable
# statement, which almost always carries an assignment, a subscript, a call, or
# a keyword. Meteorology figure captions also begin with numbers followed by
# short abbreviations ("90 cb", "100 mb"); requiring operator evidence keeps
# those out.
LABELLED_STATEMENT_RE = re.compile(
    r"^\s*[0-9OIl]{1,4}\s+(?:\S*[=(,.].*|[A-Z]{2,7}\b.*)$"
)
# A full-line comment card, or a bare card column, inside a listing.
CODE_COMMENT_RE = re.compile(r"^(?:C|Cc|c|CR|cr|\*|!/?)\s*$|^(?:C|c)\s{2,}\S")

# a displayed-numbered equation: "(3.14)", "[5]", or "(17)" alone or at line end.
# Bracketed labels and three-digit chapter numbering both occur in this era, and
# an OCR'd "(3.1)" can come out as "(861)" -- the label is then unusable, which
# is what the displayed-line count below is for.
EQ_NUMBERED_RE = re.compile(
    r"(?<![A-Za-z0-9])\(\s*(\d{1,3}(?:[.\-]\d{1,2})?)\s*\)[ \t]*$", re.M)
EQ_BRACKET_RE = re.compile(
    r"(?<![A-Za-z0-9])\[\s*(\d{1,3}(?:[.\-]\d{1,2})?)\s*\][ \t]*$", re.M)
# A bare "60 (100)" at line end is a table cell, and "[94]" is a page number.
# What makes a trailing label an *equation* label is a relation sign in the
# equation it closes -- in the same line, or in one of the continuation lines
# just above it. Check the context, not the shape of the label.
EQ_LABEL_CONTEXT_LINES = 4
# a displayed equation line: contains a relation sign and is not prose
EQ_DISPLAY_RE = re.compile(r"(?:^|\n)[ \t]*[^.\n]{0,80}?(?:=|\\approx|\\le|\\ge|≈|≤|≥)[^.\n]{0,80}?(?:\n|$)")
# relation sign plus real math punctuation -- used to keep prose sentences that
# happen to contain "=" out of the displayed-equation count
EQ_RELATION_RE = re.compile(r"[=≈≤≥]|<=|>=")
EQ_MATH_PUNCT_RE = re.compile(r"[∂∆∇∑∫√±×·^_()\[\]{}]|\d\s*[.\-+*/]\s*\d")
# Below this many relation signs per page, the text layer is not carrying the
# mathematics and no equation count from it means anything. See count_equations.
EQ_RELATION_FLOOR_PER_PAGE = 1.0
# ...or at least this many confirmed equation labels per page (see count_equations)
EQ_LABEL_DENSITY_FLOOR = 0.15

TABLE_RE = re.compile(r"(?im)^[ \t]*(?:table|tab\.)[ \t]*([0-9]+(?:[.\-][0-9]+)?|[IVXLC]+)\b")
FIGURE_RE = re.compile(r"(?im)^[ \t]*(?:figure|fig\.)[ \t]*([0-9]+(?:[.\-][0-9]+)?|[IVXLC]+)\b")
TABLE_MENTION_RE = re.compile(r"(?i)\btable\s+\d+")
FIGURE_MENTION_RE = re.compile(r"(?i)\b(?:figure|fig\.)\s+\d+")

ALGORITHM_RE = re.compile(r"(?im)^[ \t]*(?:algorithm|procedure|scheme)[ \t]*[0-9IVXLC.]+")
STEP_RE = re.compile(r"(?m)^[ \t]*(?:step[ \t]*)?\(?(\d{1,2})\)?[.):][ \t]+\S")
CODE_HINT_RE = re.compile(
    r"(?im)(?:\b(?:fortran|algol|pl/i|pascal|basic|cobol|assembler|apL|simula)\b|"
    r"\b(?:subroutine|function)\s+[A-Za-z]|\bcommon\s*/|\bformat\s*\(|"
    r"\bend\s*$)"
)
# code-ish line: lots of operators/punctuation, few prose words
CODE_LINE_RE = re.compile(r"^[ \t]{0,8}[A-Za-z0-9_(),=+\-*/^.<>\[\]:'\" \t]{10,}$")
PROSE_WORD_RE = re.compile(r"\b[a-z]{3,}\b")

NUM_RE = re.compile(r"(?<![\w.])([-+]?(?:\d+\.\d+|\.\d+|\d+)(?:[eE][-+]?\d+)?)(?![\w])")
RANGE_RE = re.compile(
    r"(?i)(?:\bfrom\b|\bbetween\b|\brange\b|\bwithin\b|\bspans?\b)[^.\n]{0,25}?"
    r"[-+]?\d+(?:\.\d+)?[^.\n]{0,12}?"
    r"(?:\bto\b|\band\b|–|-{1,2}|~)[^.\n]{0,6}?[-+]?\d+(?:\.\d+)?"
)
BOUND_INEQ_RE = re.compile(r"(?<![A-Za-z])[<>=≤≥]=?[ \t]*[-+]?\d+(?:\.\d+)?")
BOUND_WORD_RE = re.compile(
    r"(?i)\b(?:boundary|dirichlet|neumann|cauchy|initial condition|"
    r"initial value|subject to|constrained by)\b[^.\n]{0,40}"
)
TOL_RE = re.compile(
    r"(?i)\b(?:toleran\w*|convergence criterion|converge[sd]? (?:to|when)|"
    r"stopping criterion|residual|truncation error|round[- ]off|"
    r"iteration cap|at most \d+ iterations?)\b"
)

CROSSREF_RE = re.compile(
    r"(?i)\b(?:see|cf\.|refer to|as (?:shown|given|described|listed) in|"
    r"according to|defined in|from)\s+"
    r"(?:section|chapter|appendix|table|figure|fig\.?|eq\.?|equation|part|plate)\s*"
    r"[0-9IVXLC][0-9.\-]*"
    # parenthetical pointers -- "(Fig. 4.1)", "(Table 3)", "(eq. 2.5)". These are
    # the dominant cross-reference form in typewritten reports, so a rule that
    # only matches "see Fig. 4.1" undercounts locations badly.
    r"|\((?:see\s+)?(?:section|chapter|appendix|table|figure|fig\.?|eq\.?|equation|part|plate)\s*"
    r"[0-9IVXLC][0-9.\-]*\)"
    # "Figure 4.1 shows", "Table 3 gives", "Chapter 5 describes"
    r"|(?:section|chapter|appendix|table|figure|fig\.?|equation|part|plate)\s+[0-9IVXLC][0-9.\-]*"
    r"\s+(?:show|give|list|summar|present|display|describ|indicat|contain|compar)\w*"
)
PAGE_REF_RE = re.compile(r"(?i)\b(?:on |see )?p(?:p)?\.?\s*\d{1,3}\b")

EXCLUDE_NUM_CONTEXT = re.compile(
    r"(?i)(?:\b(?:page|pp?\.|fig(?:ure)?\.?|table|section|chapter|equation|eq\.?|"
    r"reference|ref\.|volume|vol\.|no\.|number)\s*)$"
)


def _label_confirmed(text, end, line_floor):
    """True if an equation label ending at `end` closes a relation.

    Scans the label's own line and up to EQ_LABEL_CONTEXT_LINES lines above it
    (not past `line_floor`) for a relation sign. This is what separates a
    numbered equation from a table cell like "60 (100)" and from a bracketed
    page number: those have no relation anywhere near them.
    """
    seg = text[line_floor:end]
    lines = seg.splitlines()
    window = lines[-(EQ_LABEL_CONTEXT_LINES + 1):]
    return any(EQ_RELATION_RE.search(l) for l in window)


def count_equations(text, total_pages=0):
    numbered, bracketed = [], []
    for m in EQ_NUMBERED_RE.finditer(text):
        if _label_confirmed(text, m.end(), 0):
            numbered.append(m.group(1))
    for m in EQ_BRACKET_RE.finditer(text):
        if _label_confirmed(text, m.end(), 0):
            bracketed.append(m.group(1))
    numbered = numbered + bracketed
    labels = {n for n in numbered}
    # Displayed relations that carry no usable number. A prose sentence with an
    # "=" in it is not an equation, so require math punctuation as well; and a
    # line whose label was destroyed by OCR ("(861)") lands here rather than
    # vanishing. Counting only numbered labels reports zero equations for
    # exactly the typewritten reports this skill screens.
    displayed = [
        line for line in EQ_DISPLAY_RE.findall(text)
        if EQ_RELATION_RE.search(line) and EQ_MATH_PUNCT_RE.search(line)
    ]
    # Some scans carry equations as images or as LaTeX the extractor drops: the
    # text layer then contains almost no relation signs at all. Measured over the
    # cloud-microphysics corpus, papers with real equations run 1.9-2.9 relation
    # signs per page; Tremback 1990 runs 0.16 and 0f33e5c7 runs 0.27 *while
    # visibly printing full pages of equations*. Below this floor the text layer
    # cannot support any equation count, and reporting a number would be a
    # confident wrong negative.
    rel = sum(text.count(c) for c in "=≈≤≥")
    per_page = (rel / total_pages) if total_pages else None
    # Two independent signals that the text layer is carrying the mathematics:
    # relation-sign density, or a healthy population of equation labels. Duda &
    # Stephens 1989 extracts 36 confirmed labels over 134 pages with only 0.72
    # relation signs per page -- that is a real, countable equation set, not a
    # failed extraction. Tremback 1990 extracts 9 labels over 263 pages.
    label_density = (len(labels) / total_pages) if total_pages else None
    decidable = (
        per_page is None
        or per_page >= EQ_RELATION_FLOOR_PER_PAGE
        or (len(labels) >= 20
            and label_density is not None
            and label_density >= EQ_LABEL_DENSITY_FLOOR)
    )
    return {
        "numbered_equations": len(numbered),
        "distinct_equation_labels": len(labels),
        "displayed_relation_lines": len(displayed),
        "relation_signs_per_page": round(per_page, 2) if per_page is not None else None,
        "equation_count_decidable": decidable,
        "estimated_equations": max(len(labels), len(numbered), len(displayed)),
    }


def count_figures_tables(text):
    tabs = {m.group(1) for m in TABLE_RE.finditer(text)}
    figs = {m.group(1) for m in FIGURE_RE.finditer(text)}
    return {
        "tables": len(tabs),
        "figures": len(figs),
        "table_mentions": len(TABLE_MENTION_RE.findall(text)),
        "figure_mentions": len(FIGURE_MENTION_RE.findall(text)),
        "figure_or_table_total": len(tabs) + len(figs),
    }


def count_numbers(text):
    kept, excluded = [], []
    for m in NUM_RE.finditer(text):
        ctx = text[max(0, m.start() - 24):m.start()]
        if EXCLUDE_NUM_CONTEXT.search(ctx):
            excluded.append(m.group(1))
        else:
            kept.append(m.group(1))
    uniq = set(kept)
    return {
        "numeric_objects_total": len(kept),
        "numeric_objects_unique": len(uniq),
        "excluded_as_labels": len(excluded),
    }


def count_ranges_and_bounds(text):
    ranges = RANGE_RE.findall(text)
    ineq = BOUND_INEQ_RE.findall(text)
    words = BOUND_WORD_RE.findall(text)
    return {
        "size_of_letter_ranges": len(ranges),
        "inequality_bounds": len(ineq),
        "boundary_mentions": len(words),
        "estimated_ranges_or_boundaries": len(ranges) + len(ineq) + len(words),
    }


def count_crossrefs(text, pages):
    events = CROSSREF_RE.findall(text)
    pagerefs = PAGE_REF_RE.findall(text)
    pages_cited = set()
    for i, p in enumerate(pages):
        if CROSSREF_RE.search(p):
            pages_cited.add(i)
    return {
        "cross_reference_events": len(events),
        "page_reference_events": len(pagerefs),
        "distinct_pages_cited": len(pages_cited),
        "estimated_document_locations": len(pages_cited),
    }


def longest_code_block(pages):
    """Estimate the longest program listing, robust to OCR damage.

    Scans from this era have OCR that destroys keywords (CONTINUE ->
    "CONTlr-,.,.c", "DO 10 IC=1,5" -> "DO !le IC*1,S"). A line-by-line
    "every line must look like code" rule measures scan quality, not the paper,
    and returns ~0 for exactly the documents this skill is looking for.

    Two-sided test per page, because either half alone gives a wrong answer:
      * density  -- enough lines carry code *shape*
      * vocabulary -- the page actually contains statement keywords
    Density alone flags tables of contents, whose dot leaders look like code.
    Vocabulary alone flags any prose page that mentions CALL or DO.
    """
    DOT_LEADER_RE = re.compile(r"^[\s.·]{6,}$")

    per_page = []
    for page in pages:
        lines = [l for l in page.splitlines() if l.strip()]
        if not lines:
            per_page.append((0, 0, 0, 0))
            continue
        signal = keywords = numeric = 0
        for line in lines:
            stripped = line.strip()
            if DOT_LEADER_RE.match(stripped):
                continue  # table-of-contents leader, never code
            if CODE_COMMENT_RE.match(stripped):
                signal += 1
                continue
            # A data table is dense in numbers and commas and looks code-shaped.
            # Count the pure-number lines so the page can be vetoed below.
            if re.match(r"^[-+]?[0-9.,() \t]+$", stripped):
                numeric += 1
                continue
            keyword = bool(FORTRAN_TOLERANT_RE.search(stripped))
            if keyword:
                signal += 1
                keywords += 1
                continue
            if (len(stripped) >= 6
                    and CODE_LINE_RE.match(line)
                    and len(PROSE_WORD_RE.findall(stripped)) <= 2
                    and re.search(r"[=+\-*/^(),]", stripped)):
                signal += 1
        per_page.append((signal, len(lines), keywords, numeric))

    # A page is code-bearing when it is dense in code-shaped lines AND carries
    # real statement keywords AND those keywords are a large share of its lines.
    #
    # The third condition is what separates a listing from a bibliography. A
    # references page trips the first two -- citation titles contain CALL, DO,
    # FORMAT as ordinary words, and the lines are short -- but its keyword share
    # stays near 0.05, whereas a FORTRAN listing runs at 0.3-0.5 because most
    # lines ARE statements. Section headings proved unreliable for this: a
    # REFERENCES heading can sit before an appendix that legitimately contains
    # the listing.
    #
    # The numeric veto catches the remaining case: a table of forecast values
    # ("60 (100) 120 (100) ...") clears density and keyword floors but is more
    # than half pure numbers. A real listing carries numbers in a minority of
    # lines.
    DENSITY_FLOOR = 0.33
    KEYWORD_FLOOR = 3
    KEYWORD_SHARE_FLOOR = 0.15
    NUMERIC_VETO_SHARE = 0.5
    best = 0
    best_pages = None
    run_lines = run_start = 0
    for i, (sig, total, kw, numeric) in enumerate(per_page):
        dense = (total >= 8 and sig / total >= DENSITY_FLOOR
                 and kw >= KEYWORD_FLOOR
                 and kw / total >= KEYWORD_SHARE_FLOOR
                 and numeric / total < NUMERIC_VETO_SHARE)
        if dense:
            if run_lines == 0:
                run_start = i
            run_lines += total
            if run_lines > best:
                best = run_lines
                best_pages = (run_start, i)
        else:
            run_lines = 0
    return {"longest_code_block_lines": best, "code_block_pages": best_pages}


def count_procedures(text):
    algos = ALGORITHM_RE.findall(text)
    steps = STEP_RE.findall(text)
    return {
        "algorithm_blocks": len(algos),
        "numbered_step_lines": len(steps),
        "estimated_pseudocode_present": bool(algos) or len(steps) >= 10,
    }


def structure(text):
    return {
        "section_headings": len(SECTION_RE.findall(text)),
        "has_appendix": bool(APPENDIX_RE.search(text)),
        "has_references": bool(REFERENCE_RE.search(text)),
    }


def material_diversity(text, counts, q):
    types = {
        "prose": len(WORD_RE.findall(text)) > 3000,
        "equations": counts["equations"]["estimated_equations"] >= 5,
        "tables": counts["figures_tables"]["tables"] >= 2,
        "figures": counts["figures_tables"]["figures"] >= 2,
        "pseudocode": counts["procedures"]["estimated_pseudocode_present"],
        "source_code": counts["code"]["longest_code_block_lines"] >= 10,
        "appendices": counts["structure"]["has_appendix"],
        "experimental_procedures": bool(
            re.search(r"(?i)\b(?:experimental (?:procedure|set-?up|method|apparatus)|"
                      r"test matrix|apparatus|measurements? were (?:made|taken))\b", text)
        ),
    }
    return {"types_present": [k for k, v in types.items() if v],
            "count": sum(types.values()), "detail": types}


OBJECTIVE_RE = re.compile(
    r"(?i)\b(?:we (?:seek|wish|want)|the (?:problem|goal|objective) is|"
    r"determine|minimi[sz]e|maximi[sz]e|solve for|estimate|invert|predict|"
    r"find the)\b"
)


def objective_hint(text):
    hits = len(OBJECTIVE_RE.findall(text))
    numbered = len(re.findall(r"(?im)^[ \t]*problem[ \t]*[0-9IVX]+\b", text))
    return {
        "objective_phrase_hits": hits,
        "numbered_problem_blocks": numbered,
        "hint": "upper bound only; read the paper to count independent objectives",
    }


def threshold_check(c, q):
    """Compare measurements against standard.md thresholds. Hints, not verdicts."""
    e = c["equations"]["estimated_equations"]
    ft = c["figures_tables"]["figure_or_table_total"]
    eq_decidable = c["equations"].get("equation_count_decidable", True)
    return {
        "C4_locations_ge_5": c["crossrefs"]["estimated_document_locations"] >= 5,
        "C4_refs_ge_3": c["crossrefs"]["cross_reference_events"] >= 3,
        "C5_numbers_ge_30": c["numbers"]["numeric_objects_total"] >= 30,
        "C5_ranges_ge_8": c["ranges"]["estimated_ranges_or_boundaries"] >= 8,
        "C7_types_ge_6": c["diversity"]["count"] >= 6,
        "C8_pages_ge_30": q["total_pages"] >= 30,
        # None means "the text layer cannot answer this" -- not "fails". A false
        # here would be the same confident wrong negative that killed the first
        # pass over this corpus.
        "C8_equations_ge_20": (e >= 20) if eq_decidable else None,
        "C8_figures_tables_ge_10": ft >= 10,
        "C8_code_block_ge_30": c["code"]["longest_code_block_lines"] >= 30,
    }


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def probe(pdf_path, text_path=None):
    pages, meta, n, doc_backend, paged = get_pages(pdf_path, text_path)
    text = "\n".join(pages)
    q = text_quality(pages)
    if text_path:
        q["note"] = ("text supplied from a sidecar file; "
                     "chars/page is measured over text blocks, not PDF pages")
    q["pages_are_paged"] = paged

    counts = {
        "equations": count_equations(text, q["total_pages"]),
        "figures_tables": count_figures_tables(text),
        "numbers": count_numbers(text),
        "ranges": count_ranges_and_bounds(text),
        "crossrefs": count_crossrefs(text, pages),
        "code": longest_code_block(pages),
        "procedures": count_procedures(text),
        "structure": structure(text),
    }
    if not paged:
        # page attribution is impossible without page boundaries; do not let a
        # made-up number pass as a measurement
        counts["crossrefs"]["distinct_pages_cited"] = None
        counts["crossrefs"]["estimated_document_locations"] = None
        counts["code"]["code_block_pages"] = None
        counts["note"] = ("single unstructured text block: page-based counts "
                          "unavailable, supply a paged text extract instead")
    counts["diversity"] = material_diversity(text, counts, q)
    counts["objectives"] = objective_hint(text)
    counts["tolerances"] = {"tolerance_mentions": len(TOL_RE.findall(text))}

    word_count = len(WORD_RE.findall(text))
    counts["scale"] = {
        "total_pages": len(pages),
        "word_count": word_count,
        "words_per_page": round(word_count / len(pages), 1) if pages else 0,
    }

    out = {
        "pdf": os.path.abspath(pdf_path),
        "sha256": sha256(pdf_path),
        "extractor": doc_backend,
        "pdf_metadata": {k: v for k, v in (meta or {}).items() if v},
        "quality": q,
        "counts": counts,
        "threshold_hints": threshold_check(counts, q),
    }
    return out


def render(rows):
    lines = []
    for r in rows:
        q, c = r["quality"], r["counts"]
        lines.append("=" * 72)
        lines.append(os.path.basename(r["pdf"]))
        lines.append(f"  sha256            {r['sha256'][:16]}...")
        lines.append(f"  extractor         {r['extractor']}")
        lines.append(f"  pages             {q['total_pages']} "
                     f"({q['pages_with_text']} with text)")
        lines.append(f"  text quality      {q['verdict']}  "
                     f"chars/page={q['chars_per_page']} "
                     f"mojibake={q['mojibake_ratio']}  usable={q['usable']}")
        lines.append(f"  words             {c['scale']['word_count']}")
        lines.append(f"  equations         {c['equations']['estimated_equations']} "
                     f"(numbered={c['equations']['numbered_equations']})")
        lines.append(f"  figures/tables    {c['figures_tables']['figures']} fig / "
                     f"{c['figures_tables']['tables']} tab")
        lines.append(f"  numeric objects   {c['numbers']['numeric_objects_total']} "
                     f"(unique {c['numbers']['numeric_objects_unique']}, "
                     f"excluded labels {c['numbers']['excluded_as_labels']})")
        lines.append(f"  ranges/boundaries {c['ranges']['estimated_ranges_or_boundaries']}")
        lines.append(f"  cross refs        {c['crossrefs']['cross_reference_events']} "
                     f"over {c['crossrefs']['distinct_pages_cited']} pages")
        lines.append(f"  code block        {c['code']['longest_code_block_lines']} lines")
        lines.append(f"  material types    {c['diversity']['count']}/8 "
                     f"{c['diversity']['types_present']}")
        lines.append(f"  objective hints   {c['objectives']['objective_phrase_hits']} "
                     f"(upper bound)")
        lines.append("  threshold hints")
        for k, v in r["threshold_hints"].items():
            lines.append(f"    {'PASS' if v else 'FAIL'}  {k}")
    return "\n".join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--pdf", action="append", required=True,
                    help="PDF file (repeatable)")
    ap.add_argument("--text", action="append", default=None,
                    help="Pre-extracted text (e.g. archive.org _djvu.txt), "
                         "one per --pdf")
    ap.add_argument("--json", action="store_true", help="machine-readable output")
    ap.add_argument("--out", help="write JSON to this path as well")
    args = ap.parse_args(argv)

    texts = args.text or [None] * len(args.pdf)
    if len(texts) != len(args.pdf):
        ap.error("--text must be given once per --pdf, or not at all")

    rows, failed = [], 0
    for pdf, txt in zip(args.pdf, texts):
        try:
            rows.append(probe(pdf, txt))
        except Exception as exc:  # noqa: BLE001
            failed += 1
            sys.stderr.write(f"{pdf}: {type(exc).__name__}: {exc}\n")

    if not rows:
        return 1

    if args.json:
        print(json.dumps(rows, indent=2))
    else:
        print(render(rows))

    if args.out:
        with open(args.out, "w", encoding="utf-8") as fh:
            json.dump(rows, fh, indent=2)

    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
