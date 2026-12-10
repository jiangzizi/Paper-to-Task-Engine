# Core Folder Workflow

Use this sequence to upload a Harbor task folder, submit the requested review
or rollout, and collect results. Replace the example folder and trial count
with the values for the request.

## 1. Initialize the CLI

With SSH key access configured, initialize once for the supplied server and account:

```bash
cf init --host "$CF_HOST" --user "$CF_SSH_USER"
```

## 2. Check storage

```bash
cf storage
```

Check available bytes before uploading or launching runs. If quota blocks
submission, find unused data with `cf storage top --kind run` or
`cf storage top --kind task`. Preview the chosen deletion and wait for it to
finish if authorized:

```bash
cf delete run "$OLD_RUN_ID" --dry-run
cf delete run "$OLD_RUN_ID" --yes --wait
cf storage
```

Deleting a run removes its traces and logs but preserves core results. See
[Results and storage](results-storage.md) for task and folder cleanup.

## 3. Upload and verify the folder

```bash
cf submit-folder ./experiment --name experiment
cf folder experiment --names-only
```

Verify the remote task list before launching work. An upload can partially
succeed. Reuse this folder for repeat runs without uploading again.

## 4. Launch detached review and rollout runs

Run only the operations requested. The full review example runs all four
checks; the rollout example runs three trials per task. The CLI currently
supports only Codex with `deepseek-flash` for review and Claude Code with
`kimi-k3.1-pro` for rollout. Omit model and harness overrides.

```bash
cf review experiment --check 'format,oracle-nop,ngrams,rubrics' --detach --k8s
cf rollout experiment -n 3 --detach --k8s
```

Save the run ID returned by each command.

## 5. Monitor progress and retrieve results

```bash
cf status
cf runs --type review --limit 20
cf runs --type rollout --limit 20
cf results "$REVIEW_RUN_ID" --details
cf results "$ROLLOUT_RUN_ID" --output json
```

Use `cf status` for active task progress and `cf runs` to look up run IDs and
states, including after a submission disconnects. When runs finish, use
`cf results` to read review verdicts and rollout metrics (best@N, mean@N,
pass@N). A finished run can still contain failed checks or trial errors.
