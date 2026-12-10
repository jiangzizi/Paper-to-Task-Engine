# Upload and Reuse Folders

Read this when preparing a batch, resolving upload conflicts, or retrying a partial upload.

## Prepare the batch

```text
experiment/
  task-a/task.toml
  task-b/task.toml
```

Each task must also include its required instructions, environment, solution and tests.
Keep unrelated directories outside the batch. Prefer folder submission even for one task.

```bash
cf submit-folder ./experiment --name experiment
cf folder experiment --output json
cf folder experiment --names-only
```

Compare the returned task IDs with the intended batch before starting work.
A submission can upload some tasks and fail on others; its exit code applies to the
whole command. Retry the same folder after fixing the reported problems.
Batch uploads keep remote tasks absent locally. Identical existing tasks are skipped. Repeated review/rollout needs no new upload.

## Add or replace one task (CLI 0.5.44+)

```bash
cf submit ./task-c --folder experiment
cf submit ./replacement --folder experiment --name task-a --replace
cf folder experiment --output json
```

The folder must already exist. `--name` selects the remote task name, defaulting
to the local directory basename. Use `--replace` only for an intended replacement:
it requires an existing target, keeps its ID, and leaves other tasks untouched.
Without it, an existing name fails. Active references block replacement; concurrent
content changes fail rather than silently overwriting another upload. Inspect the
target before retrying. Successful commands print `TASK_ID=folder/task`.

## Changed tasks

A content conflict prompts for:

| Choice | Effect |
|---|---|
| `write` | Replace the existing task, when it is not referenced by active work |
| `new` | Upload a new task version within the same folder |
| `skip` | Keep the existing remote task |

Choose according to the user's requested scope. Check the resulting IDs again:
new versions coexist with old tasks, so a folder run includes both.
Use a new folder only when a distinct batch/version is intended, not for every retry.

## Nested directories and discovery

```bash
cf submit-folder ./nested-batch --name experiment --recursive
cf folders --output json
cf tasks --folder experiment --sort name
```

Recursive discovery finds nested Harbor tasks, but remote names use task directory
basenames. Ensure basenames are unique before submitting a nested batch.
For an explicitly requested standalone upload, `cf submit ./task-a` prints its task ID.
