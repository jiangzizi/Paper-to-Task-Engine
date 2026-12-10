# Selection Standard

The contract for what counts as a usable source paper. Every criterion below is
stated as **countable objects + a numeric threshold**, so that two reviewers
looking at the same PDF arrive at the same verdict.

A paper is **selected** only if it passes all nine criteria. There is no
weighted score and no partial admission: a paper that fails C8 on the code
block is rejected even if it is otherwise magnificent.

---

## How to apply this standard

1. Measure what a script can measure first (`scripts/probe_pdf.py`). Anything
   below marked **AUTO** comes straight out of the text layer.
2. For anything marked **READ**, open the PDF and read the relevant chapters.
   Record the page numbers you counted from in `report.md`; a threshold claim
   without page numbers is not a measurement.
3. Record both the measured value and the threshold in the report, e.g.
   `equations = 41 (>= 20)`.
4. When a paper sits exactly on a boundary, mark it **BORDERLINE** and keep it
   out of the shipped corpus. The corpus is meant to be the safe end of the
   distribution, because every task adapted from a weak paper costs an author
   far more than the paper saved.

Legend: **AUTO** = decidable from extracted text. **HINT** = the script emits a
signal but a human must confirm. **READ** = requires reading and judgement.

---

## C1 — Computational problem explicitness

> **AUTO-HINT / READ**
> Count: independent problem definitions, objective functions, simulation
> targets, inverse problems, or prediction targets.
> **Threshold: at least 3 independent computational objectives.**

A computational objective is a statement of the form "determine X given Y under
constraints Z" that the paper then actually computes. An *independent* objective
is one that cannot be obtained by substituting parameters into another — a
parameter sweep across one objective counts as one objective, not ten.

Count these as separate objectives:
- a forward simulation and the inverse problem that recovers its inputs;
- an optimization over two different objective functions;
- a model fitted to two distinct experimental datasets;
- a prediction target and a design target built on the same model.

Do **not** count: restatements of the introduction's motivation, a validation
case that re-runs an existing objective with nominal parameters, or a
sensitivity study of a single model.

The script reports `objective_candidates` by scanning for "we seek", "determine",
"minimize", "maximize", "solve for", "estimate", "invert", "predict", and
numbered problem statements. Treat that number as an upper bound only.

---

## C2 — Number of result objects

> **AUTO-HINT / READ**
> Count: independently extractable or recomputable optima, parameter sets, model
> outputs, tables, curves, images, or statistics.
> **Threshold: at least 5 independent result objects spanning at least 2
> result types.**

Result types are: *numeric optimum*, *parameter set*, *model output series*,
*table*, *curve/figure*, *image*, *statistic*. A table of 40 entries is one
result object, not forty.

The point of this criterion is downstream: each result object is a potential
checkpoint for a Terminal-Bench verifier. Five is the floor at which a task
author can build a multi-stage problem without inventing intermediate answers
the paper never states.

Independence matters. A single figure with six panels showing the same quantity
at six parameter values is one result object of one type.

---

## C3 — Completeness of formal definitions

> **READ**
> Count the items below that are *explicitly* stated.
> **Threshold: at least 10 of the 12 items, explicitly stated.**

The item list:

| # | Item | What counts as explicit |
|---|---|---|
| 1 | Equations | Governing relations written out, not merely named |
| 2 | Inputs | What the computation consumes, named and dimensioned |
| 3 | Outputs | What the computation produces, named |
| 4 | Parameter ranges | Numeric bounds, or a table of values actually used |
| 5 | Units | Units stated for dimensional quantities |
| 6 | Initial conditions | For time-dependent problems |
| 7 | Boundary conditions | For spatial problems |
| 8 | Algorithm steps | Ordered procedure, not just a method name |
| 9 | Stopping criteria | Convergence test, iteration cap, tolerance |
| 10 | Error metrics | How error is defined and measured |
| 11 | Evaluation metrics | How results are judged |
| 12 | Data formats | Layout of inputs and outputs |

**Note on the count.** The originating requirement enumerates twelve named items
but labels the group as "11 items". This document treats the enumeration as
authoritative — twelve items, threshold ten. That is the same band of strictness
as the literal "9 of 11" (≈82% vs ≈89% of a slightly different denominator), and
it has the advantage that no reviewer has to decide which item to drop.

Items 6 and 7 are n/a for problems with no time or space dependence. Mark them
"n/a — not applicable" rather than "absent"; n/a items leave the denominator.
A paper with no PDE or time integration is judged on 10 items and still needs 10.

---

## C4 — Cross-section information distribution

> **AUTO**
> Count: the number of distinct document locations (chapters, appendices,
> tables, figures, page regions) that must be visited to complete one
> computational objective, and the number of cross-section or cross-page
> references between them.
> **Threshold: at least 5 document locations and at least 3 cross-section or
> cross-page references.**

This is a proxy for *hardness of comprehension*, which is what makes the
resulting task hard rather than the mathematics alone. A paper that states its
problem, method, parameters, and results on four consecutive pages yields an
easy task. A paper whose stopping criterion lives in an appendix, whose
boundary values live in a table three chapters earlier, and whose reference
solution lives in a figure the text calls "see Fig. 4.7 of Part II" yields a
task that requires real navigation.

The script counts distinct pages bearing cross-references
(`distinct_pages_cited`) and the cross-reference events themselves
(`cross_reference_events`). Add `+1` for each appendix that must be opened, and
`+1` for a separate results chapter, when you write the value into the report.

---

## C5 — Density of numerical information

> **AUTO**
> Count: parameter values, parameter ranges, constants, initial values,
> boundary values, experimental conditions, error values, reference results.
> **Threshold: at least 30 independent numerical objects, of which at least 8
> are parameter ranges or boundary conditions.**

"Independent" means the number is doing distinct work. The same Young's modulus
appearing on pages 12, 40, and 89 is one object. A table of 30 material
properties is 30 objects.

Exclude from the count: publication years, page numbers, equation numbers,
reference-list indices, and section numbers. The script attempts this filter and
reports what it excluded in `excluded` — verify the exclusion did not eat real
data.

The eight-ranges-or-boundaries floor is the discriminating part of this
criterion. A paper with 200 point values and no declared ranges cannot be
re-run under perturbed conditions, which is exactly what the downstream tasks
need.

---

## C6 — Number of algorithmic and model components

> **AUTO-HINT / READ**
> Count: independently defined algorithms, mathematical models, functions,
> programs, code modules, or experimental procedures.
> **Threshold: at least 5 computational components, including at least 2
> algorithms or models.**

A *model* here is a named set of governing relations (e.g. "the two-equation
k-epsilon closure", "the Debye-Hückel approximation"). An *algorithm* is a
named procedure (e.g. "Thomas algorithm", "a modified Marquardt search").
Wrapping a standard library call does not create a component.

The two-algorithms-or-models floor prevents a paper that is five experimental
procedures and no computation from passing as computational science.

---

## C7 — Technical material diversity

> **AUTO**
> Count how many of the eight material types are present.
> **Threshold: at least 6 of the 8 types.**

| # | Type | Script detection |
|---|---|---|
| 1 | Prose | > 3000 words |
| 2 | Mathematical equations | >= 5 numbered or displayed equations |
| 3 | Tables | >= 2 tables |
| 4 | Figures | >= 2 figures |
| 5 | Pseudocode | "Algorithm N" block or numbered step procedure |
| 6 | Source code | >= 10 consecutive code-like lines |
| 7 | Appendices | appendix section present |
| 8 | Experimental procedures | procedure/setup/test-matrix language |

Diversity is a proxy for *adaptability*: a paper using six material types can
be turned into a task with a written spec, a numeric answer, a table comparison,
and a figure reproduction, rather than a single-narrow task.

---

## C8 — Paper scale and technical density

> **AUTO**
> Count: total pages, technical pages, equations, tables, figures, algorithm
> blocks, code lines.
> **Threshold: at least 30 pages of body + appendices, at least 20 equations,
> at least 10 tables *or* figures combined, and at least one code or pseudocode
> block of at least 30 lines.**

"At least one block of 30 lines" is the single most frequent reason a paper is
rejected, and it is worth being precise about what qualifies:

- A FORTRAN listing in an appendix — qualifies, count physical lines.
- A numbered step-by-step algorithm with 30+ numbered steps — qualifies as
  pseudocode, even without a formal `Algorithm` environment.
- A flowchart drawn as a figure — does **not** qualify; there is no text to
  adapt.
- Prose that describes the method over 30 lines — does **not** qualify; the
  distinction is whether the paper commits to an ordered, line-addressable
  procedure.

Count bibliography pages as neither body nor technical pages. Count scanned
pages with no extractable text only after OCR.

### Detecting the code block on a scan — read this before failing C8

This criterion is where a screen goes wrong, in both directions, and it is worth
stating how to check it rather than trusting any number.

Scans from this era carry OCR damage that destroys keywords. Real examples from
a 1973 CSU report: `CONTINUE` extracted as `CONTlr-,.,.c`, `CALL` as `[T&21&0`,
`DO 10 IC=1,5` as `DO !le IC*1,S`. A detector that requires clean tokens scores
such a page at zero and reports "no code block" — the paper fails C8 for having
a bad scan, which is not what the criterion measures.

Check by opening the page. A qualifying block is visually unmistakable: a run
of pages where most lines begin with a label, a statement keyword, or an
identifier, under a heading like `APPENDIX D — PROGRAM LISTING`. In these old
reports it is usually tens of pages, not thirty-one lines.

Two false signals to reject:
- **Dot leaders.** Table-of-contents pages are full of `. . . . . . .` and can
  look code-shaped. They are not code.
- **Tables of symbols or parameter values.** Dense short lines with numbers, but
  no statement keywords. Also not code.

The rule of thumb: a page qualifies only if it is dense in code-shaped lines
*and* contains actual statement keywords. Density alone produces false
positives; keywords alone produce false positives on any prose page that
mentions `CALL`.

If `scripts/probe_pdf.py` reports a code block that disagrees with what you see
when you open the page, the page wins, and note the disagreement in the report.

### When the equation count cannot be measured

C8's "at least 20 equations" is the second place a screen reports a confident
zero that is really an unmeasured value. Three things break the count, all of
them common in this era:

- **OCR destroys the labels.** A printed `(3.1)` extracts as `(861)`, so every
  numbered-equation regex returns nothing.
- **The paper does not number its equations.** Many report-format documents
  write relations as displayed lines with no label at all. A label counter
  scores them zero while the page in front of you is solid mathematics.
- **Table cells impersonate labels.** A trailing `60 (100)` is a data pair, not
  equation 60. Widening the label regex to catch (1) and (2) admits hundreds of
  these.

The script therefore measures a second, independent signal: **relation signs
per page** (`=`, `≈`, `≤`, `≥`). Mathematics that the text layer truly carries
runs 1.9–2.9 relation signs per page across this corpus; documents that discuss
mathematics without printing it run 0.16–0.6. From this it reports
`equation_count_decidable`.

| `equation_count_decidable` | What to do |
|---|---|
| `true` | Use `estimated_equations` as the measurement. |
| `false` | Do **not** record a number. Write `unmeasurable` and read the page. |

A `false` is not a failure of the paper. It means this criterion was not
measured, and a criterion that was not measured cannot decide a verdict — the
same rule as the code block. Open the chapter and count displayed relations by
eye before writing anything into the scorecard. If you cannot read the pages
either (an image-only scan with no text layer), the paper is **unmeasurable**
and stays out of the shipped corpus with that reason recorded, not a FAIL.

The rule generalises: **every counter this skill runs can return "cannot
measure" instead of a number, and a "cannot measure" never decides a verdict.**
A low score on damaged input is evidence about the scan, not about the paper.


---

## C9 — Reproduction control information

> **READ**
> Count the items below that are explicitly stated.
> **Threshold: at least 8 of 11 items explicit, including at least 1
> quantitative reference result.**

| # | Item | Notes for pre-1991 papers |
|---|---|---|
| 1 | Data source | Provenance of every dataset used |
| 2 | Software version | Often absent; a named program + vendor + year is enough |
| 3 | Hardware environment | Machine model, memory, word length |
| 4 | Parameter values | The actual numbers, not "typical values" |
| 5 | Random seed | Rare before 1990; absence is expected, not disqualifying |
| 6 | Initialization | How the initial state was produced |
| 7 | Boundaries | Domain extent and boundary treatment |
| 8 | Stopping criteria | Tolerance, iteration cap |
| 9 | Error tolerances | Truncation/round-off control |
| 10 | Evaluation metrics | How the author decided it worked |
| 11 | Reference results | Published values the author compares against |

Item 11 requires **at least one quantitative reference result** — a number,
not "agreement was good". A paper whose validation section says "results
compared favourably with experiment" without a numeric comparison fails the
whole criterion.

Random seed absence (item 5) is normal for this era and is the reason the
threshold is 8 rather than 10. Do not reject a paper solely for a missing seed
when its computation is deterministic.

---

## Scorecard

Reproduce this table in `report.md` for every selected paper:

| Criterion | Threshold | Measured | Source pages | Verdict |
|---|---|---|---|---|
| C1 problem explicitness | >= 3 objectives | | | |
| C2 result objects | >= 5, >= 2 types | | | |
| C3 formal definitions | >= 10 of 12 | | | |
| C4 cross-section spread | >= 5 locations, >= 3 refs | | | |
| C5 numerical density | >= 30 objects, >= 8 ranges | | | |
| C6 components | >= 5, >= 2 algorithms/models | | | |
| C7 material diversity | >= 6 of 8 types | | | |
| C8 scale and density | >= 30 pp, >= 20 eq, >= 10 fig/tab, >= 30-line block | | | |
| C9 reproduction control | >= 8 of 11, >= 1 numeric reference | | | |

Verdict is `PASS`, `FAIL`, or `BORDERLINE`. All nine must read `PASS` for
admission.

---

## What the script can and cannot decide

| Criterion | Script decides | Script hints | Human decides |
|---|---|---|---|
| C1 | | x | x |
| C2 | | x | x |
| C3 | | x | x |
| C4 | x | | |
| C5 | x | | |
| C6 | | x | x |
| C7 | x | | |
| C8 | x | | |
| C9 | | x | x |

When the script and your reading disagree, your reading wins, but say so in the
report and give the page numbers that changed your mind. Silent overrides are
how a corpus drifts.
