# Results, Downloads and Storage

Read this when exporting evidence, interpreting missing artifacts, or freeing personal storage.

## Save results and evidence

```bash
cf results "$RUN_ID" --output json > results.json
cf trace "$RUN_ID" --task experiment/task-a --trial 1 > trace.json
cf artifacts "$RUN_ID" --output json
cf artifact "$RUN_ID" PATH --output ./artifact.json
```

Use the exact task ID and trial index from the report. `PATH` is an artifact path
returned by the listing. Download required traces before deleting or expiring artifacts.
Use `--details` for readable full reports; JSON is preferable for automation.

## Inspect usage

```bash
cf storage
cf storage --output json
cf storage --refresh
cf storage resources --kind folder --limit 50
cf storage resources --kind run --limit 50
cf storage top --kind run --limit 10
cf storage top --kind task --limit 10
```

The default quota is 100 GiB, warning at 80 GiB. Core results do not consume it.
Usage includes a measurement time; an explicit refresh can be slow.
Use the cached default for routine checks. Do not repeatedly run `cf storage --refresh`
while a submission is waiting; it may further delay acceptance.
Resource lists return `next_cursor`; pass it with `--cursor` to continue.
Shared files can make reclaimed space smaller than a folder's displayed size.
Check available space before submitting tasks or runs. At or above quota, new
submissions are blocked; accepted requests continue. Wait for cleanup to finish
and recheck `cf storage` before retrying a quota rejection.

For direct HTTP access, see [Storage API](storage-api.md).

## Preview and delete

```bash
cf delete run "$RUN_ID" --dry-run
cf delete run "$RUN_ID" --yes --wait
cf delete task experiment/task-a --dry-run
cf delete task experiment/task-a --yes --wait
cf delete folder experiment --cascade --dry-run
cf delete folder experiment --cascade --yes --wait
```

Execute only authorized deletions. `--yes` skips the interactive confirmation;
it is not a reason to expand the user's requested scope. Removed files cannot be restored.

| Target | Removed | Preserved |
|---|---|---|
| Run | Traces, logs and non-core artifacts | Metadata, complete rubric reports, trial scores and metrics |
| Task | Uploaded task payload | Historical run results and artifacts |
| Folder with `--cascade` | Folder and its tasks | Historical run results and artifacts |

Active/queued references block deletion; do not cancel them implicitly.
The default folder itself cannot be deleted. Delete its tasks individually.

```bash
cf storage operation "$OPERATION_ID"
cf storage retry "$OPERATION_ID"
cf runs --include-archived
cf results "$RUN_ID" --output json
```

Without `--wait`, save the operation ID and poll it. Retry failed cleanup after
resolving its reported blocker. Archived run IDs still return their core results.
Ordinary run artifacts normally expire 14 days after completion; check the retention
activation date in `cf storage --output json`. Core reports and scores do not expire.
