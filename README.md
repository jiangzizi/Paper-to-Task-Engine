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

Generation creates a fresh task family and authors round `r000`. A failed ladder decision triggers up to two refinement rounds by default. Set `--max-rounds N` to override the default, for example `--max-rounds 3` for up to three refinements.

To refine an existing round, supply its family and round number. The limit counts new refinements in this invocation. The command reuses a completed review and stops immediately if its ladder decision passed.

```sh
python -m src.machine refine --from harsh-1985-junction-vortex-001/r000 --max-rounds 2
```

Use `--cf-cli /path/to/cf` to select the configured host executable, `--cf-folder NAME` to override the destination with an existing folder, or `--settings PATH` to select Claude settings. The image includes Harbor 0.23, R, Fortran, C/C++, PDF tools and scientific Python.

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

`--prepare-only` creates a workspace without launching an agent or contacting CF. Preparing a refinement requires a completed parent review. Use `--runs-dir PATH` to place the runs archive elsewhere; workspace and reviews are siblings. Use `--support-root PATH` for alternative generation skills and rubrics.

If polling is interrupted, use `refine --from FAMILY/ROUND` to reconnect to the saved CF run. The host uploads the authored task package as delivered. The host polls an existing run every three minutes and retries failed result queries against the same run ID. A confirmed execution error without a ladder decision gets one automatic review retry per invocation, outside the refinement budget. Starting from that round again retries review of the same task and preserves the previous attempt. A failed scientific review at the round limit is recorded as `limit_reached`.

Run `TEST_DOCKER=1 python -m unittest discover -s tests` after building the image. Integration tests use stand-ins for Claude and CF.
