# Paper card to task

Build a Harbor science task from a paper and its card. A local Docker container runs Claude Code. The host submits each finished task to CosmosForge (CF) and uses the returned ladder decision to control refinement.

## Quick start

Use a non-root Linux account with Docker access, a native Claude Code executable on PATH, Claude settings with a reachable API endpoint, and a configured CF CLI.

```sh
conda activate harbor
docker build -t paper-task-agent:local src/machine
paper=papers-std/cluster-aerospace-engineering/aerodynamics-cfd/harsh-1985-junction-vortex
python -m src.machine "$paper"
```

Generation creates a fresh task family and authors round `r000`. A failed ladder decision triggers up to four refinement rounds by default. Set `--max-rounds N` to override the default, for example `--max-rounds 3` for up to three refinements.

To refine an existing round, supply its family and round number. The limit counts new refinements in this invocation. The command reuses a completed review and stops immediately if its ladder decision passed.

```sh
python -m src.machine refine --from harsh-1985-junction-vortex-001/r000 --max-rounds 2
```

Use `--cf-cli /path/to/cf` to select the configured host executable, `--cf-folder NAME` to override the destination with an existing folder, or `--settings PATH` to select Claude settings. The image includes Harbor 0.23, R, Fortran, C/C++, PyMuPDF, Poppler and scientific Python.

## Run the full loop

Use `--full-loop` to [connect generation, review and difficulty calibration](docs/task-pipeline.pdf).
The first passing round automatically starts four CF solver trials. No initial run ID is required.

```sh
python -m src.machine "$paper" --full-loop
python -m src.machine batch "$cluster_directory" --full-loop
python -m src.machine refine --from harsh-1985-junction-vortex-001/r001 --full-loop
```

The last command continues from a specific round and reuses its saved review and rollout.
Pass the original subject labels and limits when resuming. Without `--full-loop`, generation and ordinary refinement still stop at review.

```python
from src.machine.pipeline import run_full_loop

result = run_full_loop(paper, max_rounds=4, max_difficulty_rounds=3)
if result.get("difficulty_status") == "calibrated":
    print(result["task_path"], result["mean_at_4"])
else:
    print(result["archive"], result["status"], result.get("difficulty_status"))
```

The synchronous call accepts a paper directory and returns the final stage metadata plus absolute paths.
A review limit sets `status=limit_reached`. A difficulty limit leaves `status=passed` and sets `difficulty_status=limit_reached`.
Setting `--max-difficulty-rounds 0` still scores the first passing round. Execution errors raise exceptions.

## Calibrate difficulty separately

After a passed review, select the exact round evaluated by a CF rollout.

```sh
python -m src.machine difficulty-refine --run-id run-3ab56e95ced1 \
  --subject aerospace-engineering --subsubject rarefied-gas-hypersonics \
  --from brinker-1969-moment-sphere-002/r003 --prepare-only
```

This command reads CF even with `--prepare-only`. It requires four completed, error-free binary trials for the selected task. Other tasks may still be running. Mixed results skip authoring. For 0/4 or 4/4, the standard refinement workspace gains a read-only `input/rollout/` containing `summary.json` and four compact solver traces (`trial-1.jsonl` through `trial-4.jsonl`). The [difficulty instructions](prompts/difficulty-refine.md) extend the refinement prompt.

Omit `--prepare-only` to run up to three difficulty adjustments (`--max-difficulty-rounds 3`). Each adjustment runs format, oracle-nop, ngrams and rubrics. A failed review allows up to `--max-rounds` ordinary repairs per adjustment (default 4). If review still fails, the pipeline stops before rollout.

Each passing version gets four fresh CF trials, including the last allowed adjustment. When a completed four-trial rollout lacks valid scores, the pipeline requests one replacement set of four and saves both receipts. Manual batch recovery verifies that the original upload matches the reviewed round. A mixed score finishes calibration. Otherwise, the next adjustment uses only the latest version's traces. The reviewed round's `stage.json` records `difficulty_status`, `mean_at_4` and `evaluated_run_id` separately from review status.

To resume interrupted rollout polling, point `--from` at the round containing `cf-rollout.log` and omit `--run-id`. Keep the same round limits. The pipeline reuses the saved run and counts previous adjustments toward the limit.

## Submit a batch

```sh
python -m src.machine batch "$cluster_directory" --max-rounds 4
```

A batch launches one pipeline per paper under `<subsubject>/<paper>/` and reserves one CF folder for the entire launch, for example `environmental-science-wave-000`. The next batch for the same subject reserves the next number on CF. A single-paper launch is a batch of one. Supply `--subject` when the main subject cannot be inferred from the cluster directory. Offline preparation does not reserve a remote folder.

Within the wave, each remote task uses its paper directory name, e.g. `bahadur-1998-indian-lakes-fugacity`. Refinement replaces the existing task under that ID. Manual refinement inherits the source round's folder. Local round archives, receipts and reports retain their round numbers.

## Organize by subject

Pass `--subject` and optionally `--subsubject` to group task families. For example:

```sh
python -m src.machine "$paper" --subject aerospace-engineering --subsubject aerodynamics-cfd
python -m src.machine refine --from harsh-1985-junction-vortex-001/r000 --subject aerospace-engineering --subsubject aerodynamics-cfd
```

The task is stored at `workspace/aerospace-engineering/aerodynamics-cfd/<family>/<round>/output/task/`. The runs and reviews roots mirror that path. Each classification numbers families independently. Automatic refinements inherit the classification. For manual refinement, pass the same labels used at generation. Omitting both flags uses the original ungrouped layout.

## Stored rounds

Each paper has independently numbered families such as `<paper>-001`. Each family allocates unique increasing round numbers. Branching from an older round takes the next number and records the actual parent. Legacy flat archives are readable as `r000`.

| Path under each root | Contents |
| --- | --- |
| `workspace/<family>/<round>/work/` | Experiments and validation evidence. |
| `workspace/<family>/<round>/output/task/` | The round's task package. |
| `runs/<family>/<round>/` | Host-only stage metadata, prompt, initial workspace snapshot, live compact JSONL trace, stderr and CF receipts. |
| `reviews/<family>/<round>/report.json` | Original final CF results for that round. |

Generation uses [paper-to-task.md](prompts/paper-to-task.md). Refinement uses [refine-task.md](prompts/refine-task.md). Both prompts are mounted at `/workspace/instruction.md`. A refinement starts with the parent's task in read-only `input/task/`, a writable copy in `output/task/` and a filtered `input/report.json`. The report contains a `findings` array with every rubric criterion, its original outcome and feedback, plus the outcomes and available feedback from the other checks.

For generation and ordinary refinement, `--prepare-only` creates a workspace without launching an agent or contacting CF. Preparing a refinement requires a completed parent review. Use `--runs-dir PATH` to place the runs archive elsewhere; workspace and reviews are siblings. Use `--support-root PATH` for alternative generation skills and rubrics.

If polling is interrupted, use `refine --from FAMILY/ROUND` to reconnect to the saved CF run. The host uploads the authored task package as delivered. The host polls an existing run every three minutes and retries failed result queries against the same run ID. Transient connection failures when reading traces and artifacts get up to three retries with backoff. A confirmed review execution error without a ladder decision gets one automatic review retry per invocation, outside the refinement budget. On HTTP 402 the host waits ten minutes and resubmits the review of the same upload. Each further 402 starts another ten-minute wait. Restarts honor the remaining delay, and these retries consume no repair rounds. Starting from that round again retries review of the same task and preserves the previous attempt. A failed scientific review at the round limit is recorded as `limit_reached`.

Run `TEST_DOCKER=1 python -m unittest discover -s tests` after building the image. Integration tests use stand-ins for Claude and CF.
