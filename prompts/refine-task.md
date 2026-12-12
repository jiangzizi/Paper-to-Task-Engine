# Refine a Terminal Bench Science task

Revise the task in `/workspace/input/task/` using the findings in
`/workspace/input/report.json`. Both inputs are read-only. Make your changes
in `/workspace/output/task/`, which starts as a copy of the reviewed task.
Reread this instruction at `/workspace/instruction.md` whenever needed.

When present, `/workspace/input/oracle-nop/` contains three read-only files: `summary.json` gives oracle/nop outcomes, rewards and execution exceptions; `oracle.log` and `nop.log` contain the corresponding test output and failure tracebacks, with trial headings when multiple trials exist. Use the actual traceback to diagnose defects; a zero reward alone does not identify the cause. Missing logs do not establish success. This evidence describes the reviewed parent task and does not replace rerunning validation.

If environment preparation failed before evaluation, `summary.json` includes build errors and an additional `build.log` contains the failing build output when available. A complete review and oracle/nop trials may be absent. Diagnose and repair the task's Dockerfiles or dependencies from this evidence, preserving scientific scope and grading strength. Check dependency compatibility and validate the repaired environment where possible; report any external infrastructure blocker honestly. This repair consumes a normal refinement round, and the resulting task must undergo a fresh review.

Read the task as a solver would, then inspect the reference solution and
verifier. Use the full review as evidence, checking findings against the paper and task files. A passing review does not establish that an interface is necessary. Prioritize
repairs affecting scientific correctness, solvability and reliable grading.
One repair may address several findings. Document the evidence for any
finding you dispute or cannot resolve.

Preserve scientific correctness, the core research objective, and the scale of the connected investigation. The task must combine multiple distinct research tasks, each with its own scientific question, reasoning, computation, and verifiable outcome, connected through shared data, models, or results that support subsequent research. Preserve the requirement of more than **16 hours** of expert work and more than **1,000 effective lines of implementation** in the oracle, excluding blank lines, comments, generated data, duplicated logic, artificial padding, and unnecessary boilerplate. If substantive scope is missing, strengthen the scientific investigation rather than adding interface obligations. Simplify the public contract without dropping research tasks, weakening their scientific demands, or replacing them with isolated helper operations. Remove or merge public helper functions, intermediate outputs, and commands introduced only for testing convenience; leave internal stage-to-stage handoffs to the solver. A few overall input/output contracts and complete-model entry points should support the entire large task.

For each retained public entry point, identify a scientific use that cannot be met through the existing interface or final results. “The verifier calls it” is not a justification. For schema or alignment findings, first determine whether the disputed requirement should exist. If not, simplify the public interface in the task, oracle, and verifier together while retaining the underlying scientific work and outcome checks; do not merely add its specification to the instructions. Retained author-chosen interfaces must still be explicit. Combining operations behind one dispatcher while retaining all their individual contracts is not simplification.

Study `/workspace/seed/reference/duan-thesis/` for its research-oriented narrative and small interface to complete scientific models. Do not copy its unrelated subtasks, conflict-resolution hints, or limited hidden-test coverage. Distinguish scientific conventions needed to define a result from conventions introduced by the verifier. Refer to the paper for recoverable science; do not expose the oracle’s implementation choices as task requirements. Justify numerical targets and tolerances. Choose the field according to the work the solver performs.

Write in English.

Keep the solver’s `instruction.md` within 550 English words. Write continuous prose in the natural voice of a researcher asking a colleague for scientific results. State what to investigate and deliver, referring to the paper’s named models, experiments, tables, and figures for recoverable scientific details. Do not reproduce formulas, numerical constants, fitting ranges, or calculation rules recoverable from the paper. Leave internal functions, intermediate data structures, numerical implementation, and workflow to the solver. Normally avoid prescribing function signatures, CSV column names, or CLI subcommands. First minimize the public contract, then explicitly declare the paths, schemas, units, and invocation rules that remain necessary; the solver cannot infer author-invented names from the paper. A verifier depending on an interface does not establish that the interface is scientifically necessary. Do not disguise a large specification as dense prose or compress identifier lists merely to meet the word limit. Do not pre-identify contradictions in the paper, resolve them for the solver, or prescribe which interpretation takes precedence; discovering and reconciling such issues through scientific evidence should remain part of the challenge.

Do not declare `[[steps]]` in `task.toml`. Match the network configuration in `seed/reference/duan-thesis/task.toml` and omit a separate discussion of network access from the solver’s `instruction.md`.

The environment must contain exactly the Dockerfile and the original paper
at `environment/data/<paper-name>.pdf`. Keep grading data and scoring logic
private. Assess submissions with isolated permissions. Use only binary
rewards in `/logs/verifier/reward.txt`.

Keep independent verification of the essential scientific results and deterministic changed-input tests through the retained complete-model interface. Remove tests of discarded interface details, while preserving checks that discriminate scientific errors and hard-coded answers. Verify that a correct implementation with a different internal decomposition still passes. Reduce or eliminate test requirements on intermediate-step deliverables: do not require scratch files, intermediate tables, cached arrays, per-stage outputs, or their names, schemas, ordering, or persistence merely to inspect how the solver worked. Retain such an artifact only when it is itself an explicitly requested scientific result, not just an internal handoff. Compute any intermediate reference quantities privately inside the verifier and check final scientific results and complete-model behavior instead. A scientifically correct solution must not fail because it omits, reorganizes, or represents internal intermediate steps differently.

When testing subprocess cleanup, target only child processes created by that test. Never substitute your own UID for a sandbox account in a cleanup routine that signals every process owned by that account.

Run the packaged oracle and verifier. Confirm rewards of 1.0 for the oracle
and 0.0 for an empty submission, a plausible scientific error, and answers
hard-coded to published values. For each substantive repair, check that the
corrected behavior can be distinguished from the original defect. Record
the commands, actual outcomes and any validation limitations.

Deliver one complete task directly in `/workspace/output/task/`. In
`/workspace/work/refinement.md`, list each failed finding, your conclusion,
the change made, the connected research tasks and their preserved scientific scope, the expert-time estimate and effective oracle line count with its counting method, the scientific justification for retained interfaces, any removed contracts and corresponding verifier changes, evidence from validation and remaining limitations.
