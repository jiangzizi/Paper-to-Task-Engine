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

from .pipeline import DEFAULT_REVIEW_REPAIRS
from .reviews import allocate_wave, ladder_passed, review
from .difficulty import collect_rollout, read_rollout, run_rollout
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
    difficulty = sys.argv[1:2] == ["difficulty-refine"]
    refining = difficulty or sys.argv[1:2] == ["refine"]
    batch = sys.argv[1:2] == ["batch"]
    parser = argparse.ArgumentParser(prog="python -m src.machine" + (" " + sys.argv[1] if refining or batch else ""),
                                     description=__doc__)
    if refining:
        parser.add_argument("--from", dest="source", required=True, metavar="FAMILY[/rNNN]")
        if difficulty:
            parser.add_argument("--run-id", help="initial CF rollout ID (omit to resume a saved rollout)")
    elif batch:
        parser.add_argument("cluster", type=Path, help="directory with <subsubject>/<paper>/paper-card.md")
    else:
        parser.add_argument("paper", type=Path, help="directory containing paper.pdf and paper-card.md")
    if not difficulty:
        parser.add_argument("--full-loop", action="store_true",
                            help="automatically run four solver trials after review and calibrate difficulty")
    parser.add_argument("--max-difficulty-rounds", type=int, default=None,
                        help="maximum difficulty adjustments in calibration (default: 3)")
    parser.add_argument("--subject", help="top-level subject directory")
    parser.add_argument("--subsubject", help="subdirectory of --subject")
    parser.add_argument("--max-rounds", type=int, default=DEFAULT_REVIEW_REPAIRS,
                        help="maximum repairs per CF review stage (default: %(default)s)")
    parser.add_argument("--cf-cli", default="cf", help="host CosmosForge executable")
    parser.add_argument("--runs-dir", type=Path, default=ROOT / "runs",
                        help="archive directory (workspace/ and reviews/ are siblings)")
    parser.add_argument("--prepare-only", action="store_true")
    parser.add_argument("--support-root", type=Path, default=ROOT, help="source of .claude/skills and rubrics")
    parser.add_argument("--cf-folder", metavar="NAME", help="existing CF folder override (default: allocate a subject wave for the batch)")
    parser.add_argument("--image", default="paper-task-agent:local")
    parser.add_argument("--settings", type=Path, default=Path.home() / ".claude/settings.json")
    args = parser.parse_args(sys.argv[2:] if refining or batch else None)
    args.difficulty_only = difficulty
    if args.max_difficulty_rounds is None:
        args.max_difficulty_rounds = 3
    elif not (difficulty or args.full_loop):
        parser.error("--max-difficulty-rounds requires --full-loop or difficulty-refine")
    if args.max_difficulty_rounds < 0:
        parser.error("--max-difficulty-rounds must be nonnegative")
    if args.max_rounds < 0:
        parser.error("--max-rounds must be nonnegative")
    if args.cf_folder is not None and not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", args.cf_folder):
        parser.error("invalid --cf-folder name")
    if refining:
        return run_pipeline(args, refining=True)
    if not batch:
        return launch_paper(args)
    papers = sorted(card.parent for card in args.cluster.glob("*/*/paper-card.md"))
    if not papers or len({p.name for p in papers}) != len(papers):
        parser.error("a batch must contain papers with unique directory names")
    if args.subsubject:
        parser.error("batch reads the subsubject from each paper's parent directory")
    cluster = args.cluster.resolve()
    subject = args.subject or cluster.name.removeprefix("cluster-")
    prepare_launch(args, papers, subject)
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


def prepare_launch(args, papers, subject):
    for paper in papers:
        if not all((paper / name).is_file() for name in ("paper.pdf", "paper-card.md")):
            raise ValueError(f"missing PDF or paper card: {paper}")
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", paper.resolve().name):
            raise ValueError(f"invalid CF task name: {paper.name}")
    if not args.cf_folder and not args.prepare_only:
        if not subject or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", subject):
            raise ValueError("supply --subject or --cf-folder when the main subject cannot be inferred")
        args.cf_folder = allocate_wave(subject)


def launch_paper(args):
    classification(args.subject, args.subsubject)
    cluster = args.paper.resolve().parent.parent.name
    subject = args.subject or (cluster.removeprefix("cluster-") if cluster.startswith("cluster-") else None)
    prepare_launch(args, [args.paper], subject)
    return run_pipeline(args)


def outcome(archive, products):
    meta = json.loads((archive / "stage.json").read_text())
    return {**meta, "task_path": str(products / "output/task"), "archive": str(archive)}


def author_refinement(args, archive, products, destination, family, number, group, report, rollout=None):
    execution = collect_execution(archive, destination, report, cli=args.cf_cli,
                                  offline=args.prepare_only and rollout is None)
    runs = args.runs_dir.resolve()
    parent_meta = archive / "stage.json"
    archive, products = prepare_refinement(runs, family, number, products / "output/task", report,
                                           group=group, execution=execution, rollout=rollout)
    count = json.loads(parent_meta.read_text()).get("difficulty_round", 0) if parent_meta.exists() else 0
    mark(archive, cf_folder=args.cf_folder, difficulty_round=count + int(rollout is not None))
    author(archive, products, args)
    return archive, products, runs.parent / "reviews" / group / family / archive.name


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
        mark(archive, cf_folder=args.cf_folder, difficulty_round=0)
        author(archive, products, args)
        if args.prepare_only:
            return

    summary = None
    review_required = not args.difficulty_only
    if args.difficulty_only:
        report = json.loads((destination / "report.json").read_bytes())
        if not ladder_passed(report):
            raise ValueError("Difficulty refinement requires a passed parent review")
        if args.run_id:
            summary = read_rollout(archive, args.run_id, args.cf_cli,
                                   destination=None if args.prepare_only else destination)
        elif args.prepare_only or not (archive / "cf-rollout.log").is_file():
            raise ValueError("Supply --run-id for the initial rollout or --prepare-only")

    while True:
        if review_required:
            archive, products, destination, report = review_until_passed(
                args, archive, products, destination, family, number, group)
            if args.prepare_only or not (args.difficulty_only or args.full_loop):
                return
            if not ladder_passed(report):
                return outcome(archive, products)
            number = archive.name

        # Ordinary repairs inherit this count. Each difficulty adjustment advances it once.
        metadata = archive / "stage.json"
        count = json.loads(metadata.read_text()).get("difficulty_round", 0) if metadata.is_file() else 0
        if summary is None:
            mark(archive, difficulty_round=count, difficulty_status="rolling_out")
            summary = run_rollout(archive, destination, args.cf_cli)
        mean = summary["mean_at_4"]
        status = ("calibrated" if 0 < mean < 1 else
                  "limit_reached" if count >= args.max_difficulty_rounds else "needs_adjustment")
        print(f"{family}/{number}: mean@4={mean}, {status}", flush=True)
        if not args.prepare_only:
            mark(archive, difficulty_status=status, difficulty_round=count,
                 evaluated_run_id=summary["run_id"], mean_at_4=mean)
        if status != "needs_adjustment":
            return outcome(archive, products)
        rollout = collect_rollout(products / "output/task", destination, summary, args.cf_cli, archive=archive)
        archive, products, destination = author_refinement(
            args, archive, products, destination, family, number, group, report, rollout)
        if args.prepare_only:
            return
        number = archive.name
        review_required = True
        summary = None


def review_until_passed(args, archive, products, destination, family, number, group):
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
            return archive, products, destination, report
        archive, products, destination = author_refinement(
            args, archive, products, destination, family, number, group, report)
        number = archive.name
        if args.prepare_only:
            return archive, products, destination, report


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        sys.exit(str(error))
