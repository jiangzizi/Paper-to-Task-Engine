# Submission Waiting, Timeouts and Retries

Read this when `cf review` or `cf rollout` waits, disconnects, or fails before
printing `RUN_ID`. These commands can create costly work; avoid duplicate submissions.

## Interpret the response

| Observation | Meaning and next action |
|---|---|
| `RUN_ID=...` | Accepted. Save the ID and monitor that run instead of resubmitting. |
| `Waiting for the server to accept the submission…` | The CLI received an explicit pre-enqueue rejection and is retrying. Let this invocation finish; do not start another copy. |
| `ReadTimeout`, SSH disconnect, or connection loss | Acceptance is unknown. The server may still create the run. Inspect recent runs before any retry. |
| HTTP 503 | Read the detail; a busy service and insufficient capacity require different handling. 503 alone does not prove safe retry. |
| Quota rejection | Inspect `cf storage`; use only authorized cleanup, then recheck available capacity. |

`--detach` waits for acceptance, not task completion. A waiting message means
the submission has not yet been accepted for execution.
Do not describe a run as queued or running until the service confirms it.

CLI 0.5.36 and later retry only HTTP 503 responses carrying
`X-Cosmosforge-Not-Queued: true`, for a bounded retry window of about 60 seconds.
An in-flight request can extend that window. Network timeouts and unmarked 503s
are not retried automatically. Do not wrap the command in an unlimited retry loop.
A direct API integration should use the same explicit marker and a bounded policy.

## Recover an uncertain submission

```bash
cf --version
cf runs --folder experiment --type review --limit 50 --output json
cf runs --folder experiment --type rollout --limit 50 --output json
cf status --output json
```

With CLI 0.5.38+, replace experiment with the target folder, or use --task
with a full task ID to include containing batch runs. Use the relevant run type.
Match account, target folder/task, submission time,
requested checks or trial count, and harness/model. Do not select an older run
just because its target matches. Increase the listing limit if recent activity
hides the submission. Once identified, save its ID and fetch `cf results RUN_ID`.

If no matching run appears immediately after a timeout, acceptance can still be
pending. Recheck after a short interval. If uncertainty remains, report it and
seek service-side confirmation rather than issuing another potentially duplicate run.
Do not cancel a suspected duplicate without authorization. A confirmed cancelled
run is not active; starting a replacement still requires the user's intended scope.

## Diagnose persistent waiting

Record the CLI version, exact command, approximate submission time and timezone,
elapsed wait, and final error. Exclude tokens and credentials. Use cached
`cf storage` output if capacity is relevant; repeated `--refresh` scans can add
contention. Re-uploading unchanged tasks or creating another folder does not
resolve admission contention.

Distinguish measured evidence from a suspected cause. A fast cached probe does
not establish latency during a fresh scan, concurrent upload, or lock contention.
Report whether the request was accepted separately from whether latency is fixed.

A CLI upgrade alone cannot repair a server bottleneck.
When an outdated CLI needs updating, use a
published release, then check `cf --version`:

```bash
pip install -U cosmosforge --index-url https://pypi.org/simple
cf --version
```
