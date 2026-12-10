# Query Your Personal Quotas

Use this reference when a user asks for their quota, remaining storage, or
execution concurrency. These commands already exist in the CLI.

## Account scope

Initialize with the user's own server and SSH account using
`cf init --host "$CF_HOST" --user "$CF_SSH_USER"`. Subsequent queries use the
configured authentication token; no username flag or administrator access is
needed. Each user must use their own credentials. Do not share or print tokens.
`cf status --output json` includes `user` to identify the authenticated account.

## Storage allowance

```bash
cf storage
cf storage --output json
```

The readable output shows charged usage, quota and reservations. Use JSON for
remaining bytes and the measurement timestamp:

| JSON field | Meaning |
|---|---|
| `quota_bytes` | Configured personal storage ceiling |
| `charged_bytes` | Measured storage charged to the account |
| `reserved_bytes` | Space reserved for accepted work |
| `available_bytes` | `max(0, quota_bytes - charged_bytes - reserved_bytes)` |
| `warning`, `over_quota` | Whether usage plus reservations reaches either threshold |
| `stale` | Whether usage changed since measurement |

The defaults are 100 GiB quota and an 80 GiB warning threshold; report the
server's returned values rather than assuming these defaults. Core results are
excluded from charged storage. Available bytes are personal quota headroom;
shared disk capacity can still prevent admission.

Use cached queries routinely. Use `cf storage --refresh --output json` when a
fresh scan is needed; avoid repeated scans while a submission is waiting.
At quota, new submissions are blocked while accepted work continues. See
[Results and storage](results-storage.md) for authorized cleanup and retention.

## Execution concurrency

```bash
cf status
cf status --output json
```

The **Execution slots** table shows personal Used / Limit and Available for
Docker and Kubernetes separately. JSON exposes these under
`backends.docker.slots` and `backends.k8s.slots`:

| JSON field | Meaning |
|---|---|
| `used` | Slots currently occupied by this user |
| `limit` | This user's configured concurrent slot limit |
| `global_free` | Free slots in the shared backend pool |
| `available` | `max(0, min(limit - used, global_free))` |

A run may occupy multiple slots through concurrent tasks or rollout trials.
Available is a snapshot, not a reservation or a guarantee of immediate dispatch;
Kubernetes readiness and resource admission also apply. Slot limits are
concurrency limits, not a total run allowance or a model-token budget.
