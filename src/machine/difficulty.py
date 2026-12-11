"""Select a completed CF rollout and project solver evidence into a refinement."""
import fcntl
import json
import re
import subprocess

from .reviews import poll_results, save, save_json
from .trace import fields


def rollout_summary(results, task_id):
    matches = [task for task in (results.get("report") or {}).get("tasks", [])
               if task.get("task_id") == task_id and task.get("kind") == "rollout"]
    if len(matches) != 1:
        raise ValueError(f"Expected one rollout for {task_id}")
    task = matches[0]
    trials = task.get("trials") or []
    if (task.get("n") != 4 or task.get("error") or len(trials) != 4
            or {t.get("index") for t in trials} != {1, 2, 3, 4}
            or any(t.get("error") or type(t.get("reward")) not in (int, float)
                   or t["reward"] not in (0, 1) for t in trials)):
        raise ValueError(f"{task_id} requires four completed, error-free binary trials")
    mean = sum(t["reward"] for t in trials) / 4
    if task.get("mean_at_n") != mean:
        raise ValueError(f"Inconsistent mean@4 for {task_id}")
    return {**fields(task, "task_id", "model", "harness"), "mean_at_4": mean,
            "direction": {0: "easier", 1: "harder"}.get(mean),
            "trials": [{"index": t["index"], "reward": t["reward"], "trace": f"trial-{t['index']}.jsonl"}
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


def read_rollout(archive, run_id, cli):
    if not re.fullmatch(r"run-[a-zA-Z0-9_-]+", run_id):
        raise ValueError("Expected a valid rollout run ID")
    task_id = submitted_task(archive)
    results = json.loads(subprocess.check_output([cli, "results", run_id, "--output", "json"]))
    return dict(rollout_summary(results, task_id), run_id=run_id)


def run_rollout(archive, destination, cli):
    """Reuse the uploaded version and serialize against replacements by later rounds."""
    task_id = submitted_task(archive)
    receipt = archive / "cf-rollout.log"
    with (archive.parent / ".cf-upload.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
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
        if results.get("state") != "done":
            raise ValueError(f"CF rollout {run_id} ended with state {results.get('state')!r}")
        return dict(rollout_summary(results, task_id), run_id=run_id)


def collect_rollout(task, destination, summary, cli):
    run_id, task_id = summary["run_id"], summary["task_id"]
    instruction = (task / "instruction.md").read_text()
    folder = destination / "rollouts" / run_id
    folder.mkdir(parents=True, exist_ok=True)
    for trial in summary["trials"]:
        trace = json.loads(subprocess.check_output(
            [cli, "trace", run_id, "--task", task_id, "--trial", str(trial["index"])]))
        (folder / trial["trace"]).write_text(compact_trace(trace, instruction))
    save_json(folder / "summary.json", summary)
    return folder
