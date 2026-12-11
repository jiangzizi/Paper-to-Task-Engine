"""Prepare and run one paper-to-task workspace."""
import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from copy import copy
import filecmp
import json
import os
import re
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

from .reviews import allocate_wave, ladder_passed, review
from .execution import collect_execution
from .stages import ROOT, classification, mark, prepare, prepare_refinement, source_stage
from .trace import write_trace

REQUIRED = ("instruction.md", "task.toml", "environment/Dockerfile",
            "solution/solve.sh", "tests/test.sh")


def run(archive, products, image, claude, settings):
    uid, gid = os.getuid(), os.getgid()
    if uid == 0:
        raise ValueError("Run as a non-root user with Docker access.")
    workspace = archive / "initial-workspace"
    # Keep scratch writes off Docker's writable layer (often on the system disk).
    # Each invocation gets a private directory on the workspace volume.
    with (tempfile.TemporaryDirectory(prefix=".agent-tmp-", dir=products) as scratch,
          (workspace / "instruction.md").open("rb") as prompt,
          (archive / "trace.jsonl").open("x", encoding="utf-8") as trace,
          (archive / "agent.stderr.log").open("xb") as errors):
        command = ["docker", "run", "--rm", "--init", "-i", "--user", f"{uid}:{gid}",
                   "-v", f"{scratch}:/tmp:rw",
                   "--tmpfs", f"/tmp/agent-home:uid={uid},gid={gid},mode=700",
                   "-v", f"{workspace}:/workspace:ro",
                   "-v", f"{products}/work:/workspace/work:rw",
                   "-v", f"{products}/output/task:/workspace/output/task:rw",
                   "-v", f"{claude.resolve(strict=True)}:/usr/local/bin/claude:ro",
                   "-v", f"{settings.resolve(strict=True)}:/run/claude-settings.json:ro"]
        command.extend([image, "claude", "--print", "--model", "opus", "--settings", "/run/claude-settings.json",
                        "--output-format", "stream-json", "--verbose",
                        "--forward-subagent-text", "--dangerously-skip-permissions", "--no-session-persistence"])
        with subprocess.Popen(command, stdin=prompt, stdout=subprocess.PIPE, stderr=errors) as process:
            write_trace(process.stdout, trace)
            if code := process.wait():
                raise subprocess.CalledProcessError(code, command)
    source = workspace / "seed/paper/paper.pdf"
    if (workspace / "input").is_dir():
        pdfs = list((workspace / "input/task/environment/data").glob("*.pdf"))
        if len(pdfs) != 1:
            raise ValueError("Expected one source PDF in the reviewed task.")
        source = pdfs[0]
    finalize_task(products / "output/task", source)


def finalize_task(task, source):
    """Promote a single wrapped package and retain any siblings outside the task."""
    wrapped = task.with_name(".wrapped-task")
    if task.exists():
        if any((task / name).exists() for name in REQUIRED):
            validate(task, source)
            return
        root = task
    else:
        # Resume if interrupted between the two directory renames.
        root = wrapped
    candidates = [child for child in root.iterdir() if not child.is_symlink()
                  and child.is_dir() and (child / "task.toml").is_file()]
    if len(candidates) != 1:
        raise ValueError(f"Expected exactly one nested task package in {root}, found {len(candidates)}.")
    candidate = candidates[0]
    validate(candidate, source)
    # Relative symlinks escaping the package would change meaning after promotion.
    for entry in candidate.rglob("*"):
        if entry.is_symlink() and (entry.readlink().is_absolute()
                                   or not entry.resolve(strict=True).is_relative_to(candidate)):
            raise ValueError(f"Cannot relocate symlink in nested package: {entry}")
    if root == task:
        if wrapped.exists() or wrapped.is_symlink():
            raise ValueError(f"Cannot preserve wrapper: {wrapped} already exists.")
        task.rename(wrapped)
    (wrapped / candidate.name).rename(task)
    print(f"Promoted nested package {candidate.name} to {task}", flush=True)


def validate(task, source):
    for name in REQUIRED:
        path = task / name
        if not path.resolve().is_relative_to(task) or not path.is_file() or not path.stat().st_size:
            raise ValueError(f"Missing or invalid deliverable: {name}")

    pdfs = (task / "environment/data").glob("*.pdf")
    if not any(pdf.resolve().is_relative_to(task) and pdf.is_file()
               and filecmp.cmp(source, pdf, shallow=False) for pdf in pdfs):
        raise ValueError("Expected the source PDF in environment/data/.")


def author(archive, products, args):
    print(f"Workspace: {products}\nRun archive: {archive}", flush=True)
    if args.prepare_only:
        return
    mark(archive, status="authoring")
    try:
        binary = shutil.which("claude")
        if not binary:
            raise ValueError("Install the native Linux Claude Code CLI on the host.")
        run(archive, products, args.image, Path(binary), args.settings)
    except (OSError, ValueError, subprocess.CalledProcessError):
        mark(archive, status="author_failed")
        raise
    mark(archive, status="authored")


def main():
    refining = sys.argv[1:2] == ["refine"]
    batch = sys.argv[1:2] == ["batch"]
    parser = argparse.ArgumentParser(prog="python -m src.machine" + (" " + sys.argv[1] if refining or batch else ""),
                                     description=__doc__)
    if refining:
        parser.add_argument("--from", dest="source", required=True, metavar="FAMILY[/rNNN]")
    elif batch:
        parser.add_argument("cluster", type=Path, help="directory with <subsubject>/<paper>/paper-card.md")
    else:
        parser.add_argument("paper", type=Path, help="directory containing paper.pdf and paper-card.md")
    parser.add_argument("--subject", help="top-level subject directory")
    parser.add_argument("--subsubject", help="subdirectory of --subject")
    parser.add_argument("--max-rounds", type=int, default=2, help="maximum new refinement rounds")
    parser.add_argument("--cf-cli", default="cf", help="host CosmosForge executable")
    parser.add_argument("--runs-dir", type=Path, default=ROOT / "runs",
                        help="archive directory (workspace/ and reviews/ are siblings)")
    parser.add_argument("--prepare-only", action="store_true")
    parser.add_argument("--support-root", type=Path, default=ROOT, help="source of .claude/skills and rubrics")
    parser.add_argument("--cf-folder", metavar="NAME", help="existing CF folder override (default: allocate a subject wave for the batch)")
    parser.add_argument("--image", default="paper-task-agent:local")
    parser.add_argument("--settings", type=Path, default=Path.home() / ".claude/settings.json")
    args = parser.parse_args(sys.argv[2:] if refining or batch else None)
    if args.max_rounds < 0:
        parser.error("--max-rounds must be nonnegative")
    if args.cf_folder is not None and not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", args.cf_folder):
        parser.error("invalid --cf-folder name")
    if refining:
        run_pipeline(args, refining=True)
        return
    if batch:
        papers = sorted(card.parent for card in args.cluster.glob("*/*/paper-card.md"))
        if not papers or len({p.name for p in papers}) != len(papers):
            parser.error("a batch must contain papers with unique directory names")
        if args.subsubject:
            parser.error("batch reads the subsubject from each paper's parent directory")
        cluster = args.cluster.resolve()
    else:
        papers = [args.paper]
        cluster = args.paper.resolve().parent.parent
    for paper in papers:
        if not all((paper / name).is_file() for name in ("paper.pdf", "paper-card.md")):
            parser.error(f"missing PDF or paper card: {paper}")
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", paper.resolve().name):
            parser.error(f"invalid CF task name: {paper.name}")
    subject = args.subject
    if not subject and (batch or cluster.name.startswith("cluster-")):
        subject = cluster.name.removeprefix("cluster-")
    if not args.cf_folder and not args.prepare_only:
        if not subject or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", subject):
            parser.error("supply --subject or --cf-folder when the main subject cannot be inferred")
        args.cf_folder = allocate_wave(subject)
    if not batch:
        run_pipeline(args)
        return
    failures = []
    with ThreadPoolExecutor(max_workers=len(papers)) as pool:
        jobs = {}
        for paper in papers:
            item = copy(args)
            item.paper, item.subject, item.subsubject = paper, subject, paper.parent.name
            jobs[pool.submit(run_pipeline, item)] = paper
        for job in as_completed(jobs):
            try:
                job.result()
            except Exception as error:
                failures.append(f"{jobs[job].name}: {error}")
    if failures:
        raise ValueError("\n".join(failures))


def run_pipeline(args, refining=False):
    group = classification(args.subject, args.subsubject)
    runs = args.runs_dir.resolve()
    if refining:
        archive, products, destination = source_stage(runs, args.source, group=group)
        family, _, number = args.source.partition("/")
        number = number or "r000"
        if not args.cf_folder:
            metadata = archive / "stage.json"
            if metadata.is_file():
                args.cf_folder = json.loads(metadata.read_text()).get("cf_folder")
            receipt = archive / "cf-submit.log"
            if not args.cf_folder and receipt.is_file():
                match = re.search(r"^TASK_ID=([^/\s]+)/", receipt.read_text(), re.M)
                if match:
                    args.cf_folder = match[1]
            if not args.cf_folder and not args.prepare_only:
                if not args.subject:
                    raise ValueError("Supply --subject or --cf-folder for an unassigned legacy stage.")
                args.cf_folder = allocate_wave(args.subject)
    else:
        archive, products = prepare(args.paper, runs, args.support_root, group=group)
        family, number = archive.parent.name, archive.name
        destination = runs.parent / "reviews" / group / family / number
        mark(archive, cf_folder=args.cf_folder)
        author(archive, products, args)
        if args.prepare_only:
            return

    for remaining in range(args.max_rounds, -1, -1):
        meta = archive / "stage.json"
        if meta.is_file() and json.loads(meta.read_text())["status"] not in {
            "authored", "reviewing", "passed", "needs_refinement", "limit_reached"
        }:
            raise ValueError(f"Stage {family}/{number} has no completed authoring run.")
        if args.prepare_only:
            path = destination / "report.json"
            if not path.is_file():
                raise ValueError(f"Preparing refinement offline requires a completed review at {path}")
            report = json.loads(path.read_bytes())
        else:
            if meta.is_file():
                mark(archive, status="reviewing")
            report = review(archive, products, args.cf_folder, cli=args.cf_cli, destination=destination, group=group)
        passed = ladder_passed(report)
        status = "passed" if passed else ("needs_refinement" if remaining else "limit_reached")
        if meta.is_file():
            mark(archive, status=status)
        if passed or remaining == 0:
            print(f"{family}/{number}: {status}", flush=True)
            return
        execution = collect_execution(archive, destination, report, cli=args.cf_cli, offline=args.prepare_only)
        archive, products = prepare_refinement(runs, family, number, products / "output/task", report,
                                               group=group, execution=execution)
        number = archive.name
        destination = runs.parent / "reviews" / group / family / number
        mark(archive, cf_folder=args.cf_folder)
        author(archive, products, args)
        if args.prepare_only:
            return


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        sys.exit(str(error))
