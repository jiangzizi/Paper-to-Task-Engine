"""Host-side CF review and projection of feedback for an authoring workspace."""
import fcntl
import json
import math
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from .cf_reads import BALANCE_ERROR, BALANCE_RETRY_SECONDS, cf_read

POLL_INTERVAL_SECONDS = 180


def save(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        temp = Path(tmp.name)
        try:
            tmp.write(data)
            tmp.flush()
            temp.replace(path)
        finally:
            temp.unlink(missing_ok=True)


def save_json(path, data):
    save(path, (json.dumps(data, ensure_ascii=False, indent=2) + "\n").encode())


def decision(data):
    checks = (data.get("report") or {}).get("checks", [])
    rubric = next((item for item in checks if item["name"] == "rubrics"), {})
    return (rubric.get("ladder_check") or {}).get("passed")


def build_failures(data):
    """Recognize terminal build failures without treating arbitrary CF errors as task defects."""
    if data.get("state") not in {"done", "error"}:
        return []
    errors = [task.get("error") for task in data.get("tasks", [])]
    for check in (data.get("report") or {}).get("checks", []):
        details = check.get("details") or []
        errors.extend([details] if isinstance(details, str) else details)
    return list(dict.fromkeys(error for error in errors if isinstance(error, str)
                              and "Environment preparation failed" in error and "/build/" in error))


def provider_balance_error(data):
    return any(BALANCE_ERROR.search(str(error))
               for error in [data.get("error"), *(task.get("error") for task in data.get("tasks", []))])


def ladder_passed(data):
    if build_failures(data):
        return False
    if provider_balance_error(data) and decision(data) is None:
        raise ValueError("CF reviewer provider reported insufficient balance (HTTP 402). Resume review after service recovery.")
    if data.get("state") != "done":
        raise ValueError(f"CF review is {data.get('state')!r}; no refinement decision is available.")
    passed = decision(data)
    if type(passed) is not bool:
        raise ValueError("CF has no final ladder decision; recover the review before refining.")
    return passed


# Keep assessment policy out of free text as well as structured metadata.
POLICY = re.compile(r"\bladder(?:_check)?\b|\b(?:p|priority|tier|level)[\s_-]*[012]\b", re.I)


def feedback(text):
    if not POLICY.search(text):
        return text
    return " ".join(part for part in re.split(r"(?<=[.!?])\s+|\n+", text.strip())
                    if part and not POLICY.search(part))


def findings(data):
    items = [{"check": "environment-build", "outcome": "failed", "feedback": error}
             for error in build_failures(data)]
    for check in (data.get("report") or {}).get("checks", []):
        name = check["name"]
        if name == "rubrics":
            for criterion in check.get("criteria", []):
                items.append({"check": name, "criterion": criterion["name"],
                              "outcome": criterion["outcome"], "feedback": feedback(criterion["explanation"])})
        elif name in ("format", "oracle-nop", "ngrams"):
            details = check.get("details") or []
            if isinstance(details, str):
                details = [details]
            messages = [feedback(line) for line in details if isinstance(line, str)]
            item = {"check": name, "outcome": check["status"]}
            if any(messages):
                item["feedback"] = "\n".join(dict.fromkeys(filter(None, messages)))
            items.append(item)
    return {"findings": sorted(items, key=lambda item: (item["check"], item.get("criterion", "")))}


def allocate_wave(subject):
    """Reserve one remote folder per batch. HTTP 409 resolves concurrent launches."""
    from cosmosforge.client.cli import _client
    from cosmosforge.client.config import load_config

    prefix = f"{subject}-wave-"
    pattern = re.compile(re.escape(prefix) + r"([0-9]{3,})")
    with _client(load_config()) as client:
        listing = client.get("/folders")
        listing.raise_for_status()
        names = (row if isinstance(row, str) else row["name"] for row in listing.json())
        number = 1 + max((int(m[1]) for name in names if (m := pattern.fullmatch(name))), default=-1)
        while True:
            folder = f"{prefix}{number:03d}"
            response = client.post("/folders", data={"name": folder})
            if response.status_code != 409:
                response.raise_for_status()
                print(f"CF wave: {folder}", flush=True)
                return folder
            number += 1


def review(archive, products, folder, *, cli="cf", destination=None, group=Path()):
    """Reuse completed results or an existing run ID before starting remote work."""
    if destination is None:
        destination = products.parents[2 + len(group.parts)] / "reviews" / group / products.parent.name / products.name
    report = destination / "report.json"
    log = archive / "cf-review.log"
    family = archive.parent if re.fullmatch(r"r[0-9]{3,}", archive.name) else archive
    with (archive / ".review.lock").open("a") as lock, (family / ".cf-upload.lock").open("a") as family_lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        fcntl.flock(family_lock, fcntl.LOCK_EX)
        retried_execution = False
        while True:
            data = _review_once(archive, products, folder, cli, group, report, log)
            infrastructure_error = (data.get("state") == "error" or
                                    (data.get("state") == "done" and data.get("error")
                                     and decision(data) is None))
            if (data.get("state") in ("done", "error") and decision(data) is None
                    and not build_failures(data) and provider_balance_error(data)):
                continue  # The saved report timestamps the cooldown before the next submission.
            if build_failures(data) or not infrastructure_error or retried_execution:
                return data
            retried_execution = True
            print("CF reported an execution error. Retrying this review once.", flush=True)


def wait_for_balance_retry(record):
    remaining = max(0, math.ceil(record.stat().st_mtime + BALANCE_RETRY_SECONDS - time.time()))
    if remaining:
        print(f"CF review returned HTTP 402. Retrying the same upload in {remaining}s.", flush=True)
        time.sleep(remaining)


def _review_once(archive, products, folder, cli, group, report, log):
    destination = report.parent
    if report.is_file():
        data = json.loads(report.read_bytes())
        if build_failures(data) or (data.get("state") == "done" and type(decision(data)) is bool):
            return data
        if provider_balance_error(data):
            wait_for_balance_retry(report)
        # On an explicit restart after a terminal infrastructure failure, review
        # the existing upload again. Keep the previous result and receipt.
        if log.is_file():
            history = destination / "attempts"
            history.mkdir(exist_ok=True)
            attempt = Path(tempfile.mkdtemp(prefix="review-", dir=history))
            receipt = archive / "cf-submit.log"
            prior_target = (data.get("meta") or {}).get("task_id")
            if prior_target and not receipt.exists():
                save(receipt, f"TASK_ID={prior_target}\n".encode())
            report.rename(attempt / "report.json")
            log.rename(attempt / "cf-review.log")
    if not log.is_file():
        family = products.parent if re.fullmatch(r"r[0-9]{3,}", products.name) else products
        name = re.sub(r"-[0-9]{3,}$", "", family.name)
        receipt = archive / "cf-submit.log"
        task = products / "output/task"
        if not receipt.is_file():
            if (task / "task.toml").is_symlink():
                raise ValueError(f"Expected a regular task configuration in {task}")
            target_line = f"TASK_ID={folder}/{name}".encode()
            family_archive = archive if family == products else archive.parent
            prior_uploads = list(family_archive.glob("r[0-9]*/cf-submit.log"))
            prior_uploads.append(family_archive / "cf-submit.log")
            replace = False
            for prior in prior_uploads:
                if not prior.exists() or target_line not in prior.read_bytes().splitlines():
                    continue
                if prior.parent != family_archive and int(prior.parent.name[1:]) > (0 if archive == family_archive else int(archive.name[1:])):
                    raise ValueError(f"A newer round already owns {folder}/{name}: {prior.parent.name}")
                replace = True
            command = [cli, "submit", str(task), "--folder", folder, "--name", name]
            if replace:
                command.append("--replace")
            while True:
                try:
                    response = subprocess.check_output(command, stderr=subprocess.PIPE)
                    break
                except subprocess.CalledProcessError as exc:
                    detail = (exc.stderr or b"") + (exc.output or b"")
                    if not replace or not re.search(rb"\bresource_in_use\b", detail, re.I):
                        if detail:
                            print(detail.decode(errors="replace").rstrip(), file=sys.stderr)
                        raise
                    print(f"CF upload {folder}/{name} is in use. Retrying in {POLL_INTERVAL_SECONDS}s.", flush=True)
                    time.sleep(POLL_INTERVAL_SECONDS)
            save(receipt, response)
        task_id = re.search(rb"^TASK_ID=(\S+)$", receipt.read_bytes(), re.M)
        target = task_id[1].decode() if task_id else f"{folder}/{name}"
        rejected = archive / "cf-review-402.log"
        while True:
            if rejected.exists():
                wait_for_balance_retry(rejected)
            result = subprocess.run([cli, "review", target, "--check", "format,oracle-nop,ngrams,rubrics",
                                     "--detach", "--k8s"], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            if re.search(rb"^RUN_ID=(\S+)$", result.stdout, re.M):
                save(log, result.stdout)
                rejected.unlink(missing_ok=True)
                break
            message = (result.stdout + (result.stderr or b"")).decode(errors="replace")
            if result.returncode and BALANCE_ERROR.search(message):
                save(rejected, b"Review submission rejected with HTTP 402\n")
                continue
            if message:
                print(message.rstrip(), file=sys.stderr)
            result.check_returncode()
            raise ValueError(f"CF review returned no run ID for {target}")
    match = re.search(r"^RUN_ID=(\S+)$", log.read_text() if log.exists() else "", re.M)
    if not match:
        raise ValueError(f"Missing CF run ID for {archive}")
    run_id = match[1]
    return poll_results(cli, run_id, report)


def poll_results(cli, run_id, report):
    print(f"CF run: {run_id}", flush=True)
    while True:
        try:
            response = cf_read(subprocess.check_output, [cli, "results", run_id, "--details", "--output", "json"])
            data = json.loads(response)
        except (subprocess.CalledProcessError, json.JSONDecodeError, UnicodeDecodeError) as exc:
            print(f"CF results failed for {run_id}: {exc}. Retrying in {POLL_INTERVAL_SECONDS}s.", flush=True)
        else:
            state = data.get("state")
            if state in ("done", "error", "cancelled"):
                save(report, response)
                print(f"CF report: {report}", flush=True)
                return data
            if state not in ("pending", "queued", "running", "cancelling"):
                raise ValueError(f"Unknown CF state {state!r} for {run_id}")
        time.sleep(POLL_INTERVAL_SECONDS)
