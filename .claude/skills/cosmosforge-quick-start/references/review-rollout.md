# Review and Rollout

Read this when choosing checks, submitting a batch, or following its progress.
Review is fixed to `codex` + `deepseek-flash`. Do not override it.
Rollout is fixed to `claude-code` + `kimi-k3.1-pro`. Prefer `--k8s`.

## Review

Run only requested checks. Specify them explicitly when the user asks for a full review:

```bash
cf review experiment --check 'format,oracle-nop,ngrams,rubrics' --detach --k8s
```

| Check | What to inspect |
|---|---|
| `format` | Task structure and configuration errors |
| `oracle-nop` | Oracle reward 1.0 and nop reward 0.0 |
| `ngrams` | Reported 13-gram overlap, excluding recognized benchmark notices |
| `rubrics` | Complete rubric verdicts, criteria and explanations |

For a requested subset, use e.g. `--check 'format,rubrics'`.
Report rubric verdicts and `ladder_check` separately; do not convert one into the other.

## Rollout

```bash
cf rollout experiment -n 3 --detach --k8s
```

Lowercase `-n 3` requests three trials per task, not three trials across the folder.
Use the folder target by default; use `experiment/task-a` for a specific task only.
Do not add agent/model overrides. Set `--concurrency` only when needed and within
limits reported by the service; concurrency does not change the requested trial count.

## Follow progress

```bash
cf status
cf runs --type review --limit 20
cf runs --type rollout --output json
cf results "$RUN_ID" --details
cf results "$RUN_ID" --output json
```

`--detach` returns after the server accepts the request and provides a run ID;
it does not skip admission or storage checks. Save the ID and inspect state plus reports.
For a waiting message, timeout or HTTP rejection, use
[Submission troubleshooting](submission-troubleshooting.md) before retrying.
Use `cf status` for a snapshot of your active runs. The summary shows queue
counts and task slots by Docker or Kubernetes backend. For each running task,
look for completed checks and current review checks when known, or the number
of rollout trials finished and any errors. A displayed next result does not
mean that trial has started. Use `cf status --output json` for automation.
A completed request can still contain failed checks or trial errors.
For each rollout task, report trial rewards and best@N/mean@N/pass@N as returned;
do not replace absent rewards with zero or treat execution errors as successful trials.

Use `cf cancel "$RUN_ID"` only when cancellation is requested. It may take time
for running work to stop. Recheck status before deleting dependent task data.

## Find run IDs by folder or task (CLI 0.5.38+)

```bash
cf runs --folder experiment
cf runs --task experiment/task-a
cf runs --folder experiment --task task-a --type rollout --output json
cf runs --task experiment/task-a --include-archived --limit 100
```

`--folder` matches runs submitted for the folder and individual tasks in it.
`--task` matches a full task ID or a basename, including batch runs containing
that task. A basename can match multiple folders; use a full ID or combine
both filters to disambiguate. These filters are for personal runs, not --overview.
Filtering precedes --limit, which applies to both table and JSON output.
JSON is keyed by run ID. Increase --limit when checking all matching history;
the default is 20. Add --include-archived to include runs with deleted artifacts.
The CLI fetches the complete listing from existing servers, so large histories
may take longer. Match submission time and configuration before retrying work.
