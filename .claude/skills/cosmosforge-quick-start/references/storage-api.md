# Storage HTTP API

Use this reference for direct HTTP integrations. Authenticate every request
with the account's `X-Token`. Storage sizes are in bytes.

| Method and path | Purpose |
|---|---|
| `GET /storage` | Usage, quota, reservations, available bytes and retention; add `?refresh=true` for a rescan |
| `GET /storage/resources?kind=task&cursor=0&limit=50` | List task, run or folder sizes and active references; use `next_cursor` for the next page |
| `POST /storage/deletion-plans` | Preview deletion without removing files |
| `POST /storage/deletions` | Execute a plan with `{"plan_id":"..."}`; optional `Idempotency-Key` header |
| `DELETE /runs/{run_id}?plan_id=...` | Execute a matching single-run plan |
| `DELETE /folders/{folder}/tasks/{name}?plan_id=...` | Execute a matching task plan |
| `DELETE /tasks/{task_id}?plan_id=...` | Execute a matching plan for a legacy unfiled task |
| `DELETE /folders/{folder}?cascade=true&plan_id=...` | Execute a matching folder plan; cascade must match the preview |
| `GET /storage/operations/{operation_id}` | Poll deletion state and reclaimed bytes |
| `POST /storage/operations/{operation_id}/retry` | Retry a failed deletion operation |
| `GET /runs/{run_id}/core` | Read an archived run's preserved evidence manifest |
| `GET /runs/{run_id}/core/files/{file_id}` | Download a file listed in the manifest |

Preview with `{"kind":"run","ids":["run-id"]}` or
`{"kind":"task","ids":["experiment/task-a"]}`. For a nonempty folder, use
`{"kind":"folder","ids":["experiment"],"cascade":true}`. Inspect eligibility,
blockers and estimated reclaimed bytes before executing. Plans expire after
10 minutes and must be regenerated if targets change.

Execution returns HTTP 202 with an `operation_id` and a polling `Location`.
Wait for completion and recheck `GET /storage` before retrying a submission;
shared files can reduce how much space is reclaimed.

Quota rejection is HTTP 409 (`storage_quota_exceeded`). Active references or
changed targets can also cause 409. Unknown or other accounts' resources
return 404, removed known artifacts return 410, oversized uploads return
413, and low global capacity returns 503 (`storage_capacity_low`).
