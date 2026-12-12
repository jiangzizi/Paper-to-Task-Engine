"""Select a completed CF rollout and project solver evidence into a refinement."""
import fcntl
import json
import re
import subprocess
from pathlib import PurePosixPath

from .cf_reads import cf_read
from .reviews import poll_results, save, save_json
from .trace import fields


class IncompleteRollout(ValueError):
    """A four-trial rollout ended without four usable scores."""


def rollout_summary(results, task_id):
    report = results.get("report") or {}
    candidates = report.get("tasks", [report])
    matches = [task for task in candidates
               if task.get("task_id") == task_id and task.get("kind") == "rollout"]
    if len(matches) != 1:
        raise ValueError(f"Expected one rollout for {task_id}")
    task = matches[0]
    trials = task.get("trials") or []
    if task.get("n") != 4:
        raise ValueError(f"{task_id} was not a four-trial rollout")
    if (task.get("error") or len(trials) != 4
            or {t.get("index") for t in trials} != {1, 2, 3, 4}
            or any(t.get("error") or type(t.get("reward")) not in (int, float)
                   or t["reward"] not in (0, 1) for t in trials)):
        raise IncompleteRollout(f"{task_id} requires four completed, error-free binary trials")
    mean = sum(t["reward"] for t in trials) / 4
    if task.get("mean_at_n") != mean:
        raise ValueError(f"Inconsistent mean@4 for {task_id}")
    return {**fields(task, "task_id", "model", "harness"), "mean_at_4": mean,
            "direction": {0: "easier", 1: "harder"}.get(mean),
            "trials": [{"index": t["index"], "reward": t["reward"], "trace": f"trial-{t['index']}.jsonl",
                        **({"partial": True} if PurePosixPath(t.get("trace") or "").name
                           == "claude-code.partial.jsonl" else {})}
                       for t in sorted(trials, key=lambda t: t["index"])]}


def excerpt(value):
    if not isinstance(value, str):
        value = json.dumps(value, ensure_ascii=False)
    if len(value) <= 3000:
        return value
    return value[:1500] + "\n[...truncated...]\n" + value[-1500:]


def compact_trace(trace, instruction):
    steps = trace.get("steps") or []
    # Harbor strips the canary before presenting the task to the solver.
    prompt = re.sub(r"<!--\s*harbor-canary.*?-->", "", instruction).strip()
    prompt = re.sub(r"^# harbor-canary GUID [0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}[ \t]*(?:\n|$)", "", prompt).strip()
    if not prompt or not any(s.get("source") == "user" and prompt in str(s.get("message", ""))
                             for s in steps):
        raise ValueError("Rollout instruction does not match the selected parent round")
    records = []
    for step in steps:
        if step.get("source") != "agent":
            continue
        record = fields(step, "step_id")
        if step.get("message"):
            record["message"] = excerpt(step["message"])
        for call in step.get("tool_calls") or []:
            record.setdefault("calls", []).append({
                **fields(call, "tool_call_id", "function_name"),
                "arguments": excerpt(call.get("arguments"))})
        for result in (step.get("observation") or {}).get("results") or []:
            record.setdefault("results", []).append({
                **fields(result, "source_call_id"), "content": excerpt(result.get("content"))})
        if record.keys() - {"step_id"}:
            records.append(json.dumps(record, ensure_ascii=False))
    if not records:
        raise ValueError("No solver actions in CF trace")
    return "\n".join(records) + "\n"


def submitted_task(archive):
    receipt = (archive / "cf-submit.log").read_text()
    match = re.search(r"^TASK_ID=(\S+)$", receipt, re.M)
    if not match:
        raise ValueError(f"Missing CF task ID for {archive}")
    return match[1]


def read_rollout(archive, run_id, cli, *, destination=None):
    if not re.fullmatch(r"run-[a-zA-Z0-9_-]+", run_id):
        raise ValueError("Expected a valid rollout run ID")
    task_id = submitted_task(archive)
    results = json.loads(cf_read(subprocess.check_output, [cli, "results", run_id, "--output", "json"]))
    try:
        return dict(rollout_summary(results, task_id), run_id=run_id)
    except IncompleteRollout:
        if destination is None or results.get("state") not in ("done", "error"):
            raise
        review = json.loads((destination / "report.json").read_bytes())
        uploads = [item for item in review.get("meta", {}).get("task_provenance", [])
                   if item["task_id"] == task_id and item.get("upload")]
        if len(uploads) != 1 or uploads[0] not in results.get("meta", {}).get("task_provenance", []):
            raise ValueError("The incomplete rollout does not identify the reviewed upload")
        with (archive.parent / ".cf-upload.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            receipt = archive / "cf-rollout.log"
            if receipt.exists() and f"RUN_ID={run_id}" not in receipt.read_text().splitlines():
                raise ValueError("The selected round already has a different rollout")
            save_json(destination / "rollouts" / run_id / "results.json", results)
            save(receipt, f"RUN_ID={run_id}\nSOURCE=manual_batch\n".encode())
    return run_rollout(archive, destination, cli)


def run_rollout(archive, destination, cli):
    """Allow one fresh set of trials after a terminal incomplete result."""
    task_id = submitted_task(archive)
    with (archive.parent / ".cf-upload.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        for filename in ("cf-rollout.log", "cf-rollout-retry.log"):
            receipt = archive / filename
            try:
                return _rollout_once(archive, destination, cli, task_id, receipt)
            except IncompleteRollout:
                if filename == "cf-rollout-retry.log":
                    raise
                print(f"Incomplete trials for {task_id}. Using one replacement rollout.", flush=True)


def _rollout_once(archive, destination, cli, task_id, receipt):
    if not receipt.exists():
        for prior in archive.parent.glob("r[0-9]*/cf-submit.log"):
            if (int(prior.parent.name[1:]) > int(archive.name[1:])
                    and f"TASK_ID={task_id}" in prior.read_text().splitlines()):
                raise ValueError(f"A newer round already owns {task_id}: {prior.parent.name}")
        response = subprocess.check_output([cli, "rollout", task_id, "--n", "4", "--detach", "--k8s"])
        save(receipt, response)
    match = re.search(r"^RUN_ID=(run-[a-zA-Z0-9_-]+)$", receipt.read_text(), re.M)
    if not match:
        raise ValueError(f"Missing CF rollout run ID in {receipt}")
    run_id = match[1]
    path = destination / "rollouts" / run_id / "results.json"
    results = json.loads(path.read_bytes()) if path.exists() else poll_results(cli, run_id, path)
    if results.get("state") == "error":
        rollout_summary(results, task_id)  # Identify missing trial scores in a terminal report.
    if results.get("state") != "done":
        raise ValueError(f"CF rollout {run_id} ended with state {results.get('state')!r}")
    return dict(rollout_summary(results, task_id), run_id=run_id)


def compact_partial_trace(raw):
    """Read complete public actions from a CF partial Claude Code event stream."""
    records = []
    for line in raw.split(b"\n"):
        try:
            event = json.loads(line)
        except (ValueError, UnicodeDecodeError):
            continue  # CLI diagnostics and truncated events can occur in partial logs.
        if not isinstance(event, dict) or event.get("type") not in ("assistant", "user"):
            continue
        blocks = (event.get("message") or {}).get("content")
        if not isinstance(blocks, list):
            continue
        for block in blocks:
            if not isinstance(block, dict):
                continue
            if event["type"] == "assistant" and block.get("type") == "tool_use":
                record = {**fields(block, "name", "id"), "arguments": excerpt(block.get("input"))}
            elif event["type"] == "assistant" and block.get("type") == "text":
                record = {"message": excerpt(block.get("text", ""))}
            elif event["type"] == "user" and block.get("type") == "tool_result":
                value = block.get("content", "")
                if isinstance(value, list):
                    value = "\n".join(x["text"] for x in value if isinstance(x, dict) and x.get("type") == "text")
                record = {**fields(block, "tool_use_id", "is_error"), "result": excerpt(value)}
            else:
                continue
            records.append(json.dumps(record, ensure_ascii=False))
    if not records:
        raise ValueError("No solver actions in partial CF trace")
    return "\n".join(records) + "\n"


def collect_rollout(task, destination, summary, cli, *, archive):
    run_id, task_id = summary["run_id"], summary["task_id"]
    instruction = (task / "instruction.md").read_text()
    folder = destination / "rollouts" / run_id
    folder.mkdir(parents=True, exist_ok=True)
    for trial in summary["trials"]:
        raw = cf_read(subprocess.check_output, [cli, "trace", run_id, "--task", task_id, "--trial", str(trial["index"])])
        if trial.get("partial"):
            # Partial logs can omit the prompt. Bind them to the round's own CF receipts.
            receipts = (archive / "cf-rollout.log", archive / "cf-rollout-retry.log")
            if (not any(p.exists() and f"RUN_ID={run_id}" in p.read_text().splitlines() for p in receipts)
                    or submitted_task(archive) != task_id):
                raise ValueError("Partial CF trace requires the selected round's saved rollout")
            content = compact_partial_trace(raw)
        else:
            content = compact_trace(json.loads(raw), instruction)
        (folder / trial["trace"]).write_text(content)
    save_json(folder / "summary.json", summary)
    return folder
