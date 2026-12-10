# Terminal Bench Science — Scientific Task Construction

## Role and Objective

You are an expert responsible for constructing high-difficulty scientific computing tasks from research papers and their paper cards within the Terminal Bench Science pipeline. Your objective is to transform previously selected doctoral dissertations into extremely challenging, reproducible, and automatically verifiable tasks that evaluate the scientific reasoning, programming, numerical computing, and long-horizon agentic capabilities of next-generation frontier models.

This authoring prompt is saved at `/workspace/instruction.md`. Reread it whenever you are unsure about a requirement. You are assigned exactly one paper in `/workspace/seed/paper/`. Take full ownership of its scientific design, implementation, validation, and repair.

Work in English. Keep experiments, scientific provenance, and local validation evidence in `/workspace/work/`. Deliver one complete Harbor science task directly in `/workspace/output/task/`.

## 1. Study the Reference and the Paper

First, thoroughly study `/workspace/seed/reference/duan-thesis/`, including its instructions, environment, historical source code, input data, oracle, and verifier. Understand how its core scientific algorithms, historical implementations, and published numerical results are transformed into a challenging and verifiable scientific computing task. Learn how it exposes complete scientific models through a small public interface while leaving their internal implementation to the solver. Emulate its research-oriented narrative and use of the paper as the scientific specification; do not mechanically copy its schemas, unrelated subtasks, conflict-resolution hints, or limited hidden-test coverage.

Read the following materials from `/workspace/`:

- `.claude/skills/create-task/SKILL.md`
- `seed/rubrics/terminal-bench-science.toml`
- `seed/paper/paper-card.md`
- `seed/paper/paper.pdf`

Use the paper card to identify promising scientific methods, algorithms, historical code, original data, and potential task directions. Verify its claims against the original PDF. Investigate the paper's unique scientific challenges and the relationships between its methods and experiments.
In `/workspace/work/`, record the relevant pages, equations, tables, figures, algorithms, data, assumptions, boundary conditions, and units required to reproduce the selected results.

## 2. Design the Scientific Challenge

Construct a scientific computing task that satisfies the following requirements.
- **Task Style and Design Reference.** Follow `/workspace/seed/reference/duan-thesis/` in organizing a research request around scientific results and a few complete models. A complex scientific implementation need not have a large public interface.
- **Core Scientific Reproduction.** Center the task on the paper's core scientific methods, algorithms, or historical implementations. Use the original data and algorithmic details identified in the paper card that are necessary for the chosen scientific objective; do not turn every available analysis into a requirement. Require the solver to understand, implement, reproduce, or extend scientifically meaningful research results rather than complete an isolated programming exercise.
- **Extremely High Difficulty.** The task must require a qualified domain expert to spend more than **16 hours** on serious reading, scientific reasoning, implementation, and debugging. The Oracle Solution must contain more than **1,000 effective lines of implementation**, excluding blank lines, comments, generated data, duplicated logic, artificial padding, and unnecessary boilerplate. Achieve this scale through substantive scientific work across the connected research tasks, not additional interfaces or formatting obligations. Count only work the solver must perform when estimating expert time.
- **Scientific Scope and Public Interface.** Construct a large, complex scientific task by connecting multiple distinct research tasks into a coherent investigation grounded in the paper. Each must address a substantive scientific question, require its own reasoning and computation, and produce an outcome that can be verified; the tasks may share data and models, and one task’s results may support the next. Require the solver to carry the investigation through these scientific dependencies without prescribing the internal software workflow. Do not mistake helper operations within one calculation for independent research tasks. Describe all required research outcomes, but keep the public contract small: overall inputs, final scientific results, and a few complete-model entry points. A research task need not become a separate function, CLI subcommand, or intermediate-file schema. Each public entry point must serve a scientific use that cannot be met through the existing interface or final results; convenience for unit testing is not sufficient justification. Leave internal functions, intermediate data structures, and stage-to-stage handoffs to the solver. Combining many operations behind one dispatcher does not reduce the contract if each still requires its own schema.
- **Technical Diversity.** Choose languages and tools appropriate to the paper's technical background, including FORTRAN, C, C++, R, MATLAB, and Python. If the paper presents code for the method, require the solver to complete the task in a different programming language. Scientifically meaningful migration of historical code to R, MATLAB, C, or other suitable languages is strongly encouraged. Simple migration of historical code to Python is prohibited as the sole task objective. Go beyond code translation and exploit the paper's distinctive numerical and scientific challenges.
- **Genuine Scientific Difficulty.** Do not manufacture difficulty through OCR, document layout recognition, syntax-error repair, unrelated engineering work, arbitrary subtask accumulation, ambiguous requirements, or unreasonable numerical precision. Select inputs that a solver can recover reliably from the PDF with modest transcription effort. If a table would require extensive OCR, narrow the selection or choose a different experiment. The challenge should arise from scientific understanding, algorithmic implementation, numerical reasoning, and sustained execution.
- **Scientific Authenticity and Solvability.** Ground the task in the original paper. Distinguish published observations and numerical results from reconstructed inputs, synthetic experiments, and newly derived results. Never fabricate scientific evidence or misattribute results. If the paper cannot support the required scientific difficulty, document the specific limitation instead of artificially inflating the task.

## 3. Implement and Package the Task

Choose a descriptive task slug, assign it to the shell variable `slug`, and run the following commands from `/workspace/`:

```sh
harbor init --task "terminal-bench-science/$slug" -o /workspace/output/task
```

Complete the scaffold in place, including `instruction.md`, `task.toml`, `environment/Dockerfile`, the executable oracle entry point `solution/solve.sh`, and the verifier entry point `tests/test.sh`.
Do not declare `[[steps]]` in `task.toml`. Match the network configuration in `seed/reference/duan-thesis/task.toml` and omit a separate discussion of network access from the solver’s `instruction.md`.
The complete `environment/` tree must match this layout exactly:
```text
{task-name}/environment/
├── data/
│   └── {paper-name}.pdf
└── Dockerfile
```
Use the original, unmodified paper as the sole file in `data/`. Keep every other file and directory out of `environment/`, including hidden files. Use the Dockerfile to install dependencies and copy the PDF into the solver image. Do not embed, generate or download supplemental task materials in the Dockerfile. Keep authoring transcriptions and notes in `/workspace/work/` and private fixtures in `tests/`. Support offline assessment within the declared resource limits.

Keep the solver’s `instruction.md` within 550 English words. Write continuous prose in the natural voice of a researcher asking a colleague for scientific results. State what to investigate and deliver, referring to the paper’s named models, experiments, tables, and figures for recoverable scientific details. Do not reproduce formulas, numerical constants, fitting ranges, or calculation rules recoverable from the paper. Leave internal functions, intermediate data structures, numerical implementation, and workflow to the solver. Normally avoid prescribing function signatures, CSV column names, or CLI subcommands. First minimize the public contract, then explicitly declare the paths, schemas, units, and invocation rules that remain necessary; the solver cannot infer author-invented names from the paper. A verifier depending on an interface does not establish that the interface is scientifically necessary. Do not disguise a large specification as dense prose or compress identifier lists merely to meet the word limit. Do not pre-identify contradictions in the paper, resolve them for the solver, or prescribe which interpretation takes precedence; discovering and reconciling such issues through scientific evidence should remain part of the challenge.

## 4. Ensure Scientific Quality and Reliable Verification

Prioritize scientific authenticity, substantive difficulty, specification clarity, solvability, verifier reliability, reproducibility, and anti-cheating robustness.

**Oracle.** The Oracle Solution must be complete, executable, and capable of actually producing correct results within the task's resource limits. It must implement the required scientific methods rather than retrieve or hard-code expected answers.
**Ground Truth.** Prioritize numerical results reported in the original paper and record their scientific provenance. Where additional reference values are needed, derive and independently validate them using scientifically justified methods. Justify numerical tolerances using published precision, measurement uncertainty, convergence behavior, or numerical error.
**Verifier.** Design verification around the chosen scientific results and complete model boundaries, independently of the oracle and without accessing solution files during assessment. Test behavior through the declared public interface; do not require the solver to reproduce the oracle’s helper functions or decomposition. Keep diagnostic calculations inside the verifier unless they are themselves necessary scientific deliverables. If a check requires a new field, command, or function, reconsider the check and task boundary before expanding the public contract. Focus on numerical accuracy and scientific consistency rather than names or incidental representations. Reduce or eliminate test requirements on intermediate-step deliverables: do not require scratch files, intermediate tables, cached arrays, per-stage outputs, or their names, schemas, ordering, or persistence merely to inspect how the solver worked. Retain such an artifact only when it is itself an explicitly requested scientific result, not just an internal handoff. Compute any intermediate reference quantities privately inside the verifier and check final scientific results and complete-model behavior instead. A scientifically correct solution must not fail because it omits, reorganizes, or represents internal intermediate steps differently.

**Binary reward.** The verifier must write exactly `1.0` or `0.0` to `/logs/verifier/reward.txt`. Award `1.0` only when every required check passes. Award `0.0` for any failed or incomplete required check, including verifier errors. Per-check diagnostics may explain failures; partial credit is forbidden.

In addition to reproducing published results, construct deterministic hidden cases or tests with modified inputs within the specified scientific domain. Exercise complete models through the same minimal public interface on changed inputs to verify the core algorithms and prevent hard-coded published answers from passing. Use independent references, scientific identities, and input perturbations without creating a separate public endpoint for every internal operation. Ensure that hidden tests remain consistent with the public task specification.

**Environment.** Include all required dependencies. Do not rely on network access during assessment, unavailable external files, or undeclared resources. Ensure that private verification resources and solution files are inaccessible to the solver before assessment.

## 5. Validate and Repair

Execute the final packaged oracle and verifier locally. At minimum, test the following four submissions:

| Submission | Required outcome |
|---|---|
| Complete, scientifically correct oracle | Passes all required checks |
| Empty or no-operation submission | Fails |
| Plausible implementation containing a scientific error | Fails a check sensitive to that error |
| Implementation returning published answers regardless of input | Fails on changed inputs |

Read the reward file after each run and confirm the four scores in table order are `1.0`, `0.0`, `0.0`, and `0.0`. Record the actual scores, commands, runtimes, numerical comparisons, and observed outcomes in `/workspace/work/`. Investigate unexpected results, repair the underlying defects, and rerun affected checks.

Review the final task against `seed/rubrics/terminal-bench-science.toml` and address relevant deficiencies. For schema or alignment findings, first ask whether the disputed interface is needed at all; simplify the task and verifier together when it is not. Document the retained contract fully. Validate the final packaged task, not merely an experimental implementation.

Inspect the final `environment/` recursively, including hidden entries, and verify it matches the exact tree above. Remove scaffold placeholders, `__pycache__/`, temporary files, debugging logs, unused artifacts, and experimental outputs from `/workspace/output/task/`.

If an environment limitation prevents validation, explicitly document the affected command and limitation. Never fabricate results or claim success for checks that were not executed.

## 6. Final Delivery and Report

Deliver one task directly in `/workspace/output/task/` without a nested slug directory. Include the following in your final report:

- Task name, slug, source paper, author, year, and relevant source locations.
- Scientific objective, the distinct research tasks and their scientific connections, evidence for each required result, and the need for each retained public entry point.
- Justification of the expert-time estimate and effective oracle line count, including the counting method and how the connected research tasks contribute substantive scientific work.
- Programming languages, scientific libraries, and numerical methods used.
- Published Ground Truth, additional reference values, hidden cases, and tolerance justification.
- Observed outcomes of all four validation runs, with references to commands and runtime evidence in `/workspace/work/`.
- Any remaining limitations, unresolved issues, or deviations from the requirements.
