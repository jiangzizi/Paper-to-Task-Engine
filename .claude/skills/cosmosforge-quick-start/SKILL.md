---
name: cosmosforge-quick-start
description: Use the CosmosForge CLI to upload Harbor task folders, submit reviews and rollouts, monitor runs, retrieve results, and manage storage quotas.
---

# CosmosForge Quick Start

Read references only as needed:

- [Core workflow](references/workflow.md): initialize, check quota, upload a folder, submit detached runs, and retrieve results.
- [Folders and uploads](references/folders.md): batch layout, conflicts and partial uploads.
- [Review and rollout](references/review-rollout.md): checks, trial counts and progress.
- [Submission troubleshooting](references/submission-troubleshooting.md): waiting messages, timeouts and safe retry decisions.
- [Results and storage](references/results-storage.md): downloads, quotas and deletion.
- [Personal quotas](references/quotas.md): current account, storage allowance and execution slots.
- [Storage API](references/storage-api.md): authenticated quota, deletion and archive endpoints for direct API clients.

Use the supplied account/server. Install with `pip install -U cosmosforge`, configure SSH, then initialize:

```bash
cf init --host "$CF_HOST" --user "$CF_SSH_USER"
cf --version
```

Use `--port` only when a different service port is supplied. Do not print tokens.

Quota queries use the currently configured account's token. Every user can run
`cf storage --output json` for personal storage allowance and remaining bytes,
and `cf status` for personal Docker/Kubernetes execution slots. See
[Personal quotas](references/quotas.md) for fields and capacity interpretation.

Before submitting tasks or starting new runs, use `cf storage` to check remaining
space. At or above quota, new submissions are blocked; accepted work continues.
Use `cf storage top` to find cleanup candidates. Preview with
`cf delete run RUN_ID --dry-run` (or the matching task/folder command), and wait
for authorized cleanup before retrying.

## Upload and browse

Prefer a folder workflow: upload with `cf submit-folder`, then review and roll
out the remote folder as a batch, even when it currently contains one task.
Each immediate child of a batch directory must contain its own `task.toml`.
Reuse the same folder; unchanged tasks are skipped. Version only changed tasks.
Do not create timestamped folders for each review, rollout, or retry.

```bash
cf submit-folder ./experiment --name experiment
cf folders
cf folder experiment --output json
cf tasks --folder experiment
cf submit ./task-c --folder experiment
cf submit ./replacement --folder experiment --name task-a --replace
```

CLI 0.5.44+ supports the single-task commands above; use `--replace` only for intended replacement.
Check the returned task IDs and folder contents: uploads can partially succeed.
For conflicts, choose write/new/skip as requested; active references block overwriting.

## Review and rollout

Prefer `experiment` to review or roll out the whole folder. Target
`experiment/task-a` only when working on a specific task. Run only requested
checks. Review is fixed to `codex` + `deepseek-flash`; rollout is fixed to
`claude-code` + `kimi-k3.1-pro`. Do not override either combination. Prefer `--k8s` for both commands.
Use lowercase `-n` for trials per task.

```bash
cf review experiment --check 'format,oracle-nop,ngrams,rubrics' --detach --k8s
cf rollout experiment -n 3 --detach --k8s
cf status
cf runs --limit 20
cf runs --type rollout --output json
cf results "$RUN_ID" --details
cf results "$RUN_ID" --output json
cf cancel "$RUN_ID"
```

`--detach` still waits for acceptance and a run ID. Save each run ID.
For waiting messages or submission errors, follow
[Submission troubleshooting](references/submission-troubleshooting.md).
If submission disconnects, check `cf runs` before retrying.
Use `cf results RUN_ID` to see completed task reports while the review or rollout is still running.
Use the `cf status` dashboard for active runs: it shows queued and running
tasks, review checks finished or in progress when known, and completed rollout
trials per task. Use `cf runs` for run IDs and historical states.
CLI 0.5.38+ supports `cf runs --folder experiment` and
`cf runs --task experiment/task-a`, including containing batch runs. See
[Review and rollout](references/review-rollout.md) for name matching and limits.
Fetching results successfully does not mean the run passed. Report rubric
verdicts and `ladder_check` separately; report best@N, mean@N, and pass@N per
task, leaving unavailable metrics unset. Cancellation may take time to finish.

## Evidence and cleanup

Download needed traces before deletion or expiry. Preview deletions first;
`--yes` is for already authorized deletion. Run deletion removes traces and
logs but preserves core results, retrievable with `cf results RUN_ID`.
Active references block deletion; do not cancel them implicitly. See
[Results and storage](references/results-storage.md) for download commands,
retention and cleanup details.
