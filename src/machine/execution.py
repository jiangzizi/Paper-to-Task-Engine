"""Retain CF oracle/nop execution evidence for refinement, without rubric traces."""
import json
from pathlib import Path, PurePosixPath
import re
import subprocess

from .cf_reads import cf_read
from .reviews import build_failures, save_json


def compact_execution(source, destination):
    """Expose only the outcome and diagnostic text, keeping raw artifacts on the host."""
    raw = json.loads((source / "summary.json").read_text())
    index = json.loads((source / "index.json").read_text())
    summary = {"run_id": raw["run_id"], "runs": raw.get("runs", []),
               "details": [detail for check in raw.get("checks", [])
                           for detail in (check.get("details") or [])], "trials": []}
    destination.mkdir(parents=True)
    errors = raw.get("build_errors") or build_failures(raw)
    if errors:
        summary["build_errors"] = errors
        summary["build_log"] = "build.log"
        sections = []
        for entry in index["files"]:
            path = source / entry["path"]
            if "build" in path.parts and path.suffix == ".log" and path.stat().st_size:
                sections.append(f"--- {entry['path']} ---\n{path.read_text(errors='replace')}")
        (destination / "build.log").write_text("\n\n".join(sections) if sections else
                                               "Build logs were not retained by CF. See summary.json for the error.\n")
    for agent in ("oracle", "nop"):
        sections = []
        for entry in index["files"]:
            if entry.get("agent") != agent:
                continue
            path = source / entry["path"]
            trial = json.loads(path.read_text())
            summary["trials"].append({
                "agent": agent, "trial": entry.get("trial"),
                "started_at": trial.get("started_at"),
                "rewards": (trial.get("verifier_result") or {}).get("rewards"),
                "exception": trial.get("exception_info"), "log": f"{agent}.log"})
            sections.append(f"=== {agent}: {entry.get('trial')} ({trial.get('started_at')}) ===")
            found = False
            for name in ("verifier/test-stdout.txt", "verifier/test-stderr.txt",
                         "exception.txt", "agent/oracle.txt", "agent/stdout.txt", "agent/stderr.txt"):
                log = path.parent / name
                if log.is_file() and log.stat().st_size:
                    sections.append(f"--- {name} ---\n{log.read_text(errors='replace')}")
                    found = True
            if not found:
                ctrf = path.parent / "verifier/ctrf.json"
                if ctrf.is_file():
                    tests = json.loads(ctrf.read_text()).get("results", {}).get("tests", [])
                    for test in tests:
                        if test.get("status") == "failed":
                            sections.append(f"--- {test.get('name')} ---\n{test.get('trace', '')}")
                            found = True
            if not found:
                sections.append("No nonempty execution logs retained by CF for this trial.")
        (destination / f"{agent}.log").write_text(
            "\n\n".join(sections) + "\n" if sections else "No trial details retained by CF. See summary.json.\n")
    save_json(destination / "summary.json", summary)


def execution_artifact(name):
    path = PurePosixPath(name)
    if path.is_absolute() or ".." in path.parts or "\\" in name:
        raise ValueError(f"Unsafe CF artifact path: {name}")
    parts = path.parts
    if "rubrics" in parts or "task-configs" in parts:
        return False
    if path.name in {"oracle-nop-attempt.json", "oracle-nop-attempts.json"}:
        return True
    if "build" in parts and path.suffix == ".log":
        return True
    if "oracle-nop" not in parts:
        return False
    tail = parts[parts.index("oracle-nop") + 1:]
    if "task" in tail or "artifacts" in tail:
        return False
    return (path.name in {"result.json", "exception.txt", "exception.json"}
            or path.suffix == ".log"
            or ("verifier" in tail and path.suffix in {".txt", ".json", ".xml"})
            or ("agent" in tail and path.name in {
                "oracle.txt", "stdout.txt", "stderr.txt"}))


def collect_execution(archive, destination, data, *, cli="cf", offline=False):
    checks = [c for c in (data.get("report") or {}).get("checks", []) if c["name"] == "oracle-nop"]
    errors = build_failures(data)
    if not checks and not errors:
        return None
    receipt = archive / "cf-review.log"
    match = re.search(r"^RUN_ID=([A-Za-z0-9_-]+)$", receipt.read_text(), re.M)
    if not match:
        raise ValueError(f"Missing CF run ID for execution logs: {archive}")
    run_id = match[1]
    output = destination / "execution" / run_id
    manifest = output / "index.json"
    if manifest.is_file():
        cached = json.loads(manifest.read_text())
        if cached.get("complete") and all((output / f["path"]).is_file() for f in cached["files"]):
            return output
    if offline:
        raise ValueError(f"Fetch execution logs online before offline refinement: {output}")
    listing = json.loads(cf_read(subprocess.check_output,
        [cli, "artifacts", run_id, "--output", "json"]))
    files = [f for f in listing["files"] if execution_artifact(f["path"])]
    if errors:
        referenced = {match for error in errors for match in re.findall(r"/harbor/(\S+\.log)", error)}
        files = [f for f in files if f["path"] in referenced]
    save_json(output / "summary.json", {
        "run_id": run_id, "state": data.get("state"),
        "runs": (data.get("report") or {}).get("runs", []),
        "checks": checks, "tasks": data.get("tasks", []),
        "build_errors": errors,
    })
    entries = []
    for item in files:
        target = output / "files" / item["path"]
        target.parent.mkdir(parents=True, exist_ok=True)
        temporary = target.with_name(target.name + ".download")
        cf_read(subprocess.run, [cli, "artifact", run_id, item["path"], "--output", str(temporary)],
                       check=True, stdout=subprocess.DEVNULL)
        temporary.replace(target)
        entry = {"path": str(target.relative_to(output)), "bytes": target.stat().st_size}
        if target.name == "result.json":
            trial = json.loads(target.read_text())
            agent = (trial.get("config") or {}).get("agent") or {}
            entry.update(trial=trial.get("trial_name"), agent=agent.get("name"))
        entries.append(entry)
    save_json(manifest, {"run_id": run_id, "complete": True, "files": entries,
                        "note": "Only artifacts retained by CF are available. Missing files are not evidence of success."})
    print(f"CF execution evidence: {output} ({len(entries)} files)", flush=True)
    return output
