"""Allocate independent task families and immutable round inputs."""
import json
from pathlib import Path
import re
import shutil

from .reviews import findings, save_json
from .execution import compact_execution

ROOT = Path(__file__).resolve().parents[2]


def allocate(directory, siblings, prefix):
    pattern = re.compile(re.escape(prefix) + r"([0-9]{3,})")
    highest = max((int(match[1]) for root in (directory, *siblings) if root.is_dir()
                   for path in root.iterdir() if (match := pattern.fullmatch(path.name))), default=0)
    while True:
        highest += 1
        archive = directory / f"{prefix}{highest:03d}"
        try:
            archive.mkdir(mode=0o700)
        except FileExistsError:
            continue
        return archive


def classification(subject, subsubject):
    if subsubject is not None and subject is None:
        raise ValueError("--subsubject requires --subject")
    parts = [part for part in (subject, subsubject) if part is not None]
    for part in parts:
        if not part.strip() or part in (".", "..") or "/" in part or "\\" in part:
            raise ValueError("Each subject or subsubject must be one directory name.")
    return Path(*parts)


def allocate_archive(runs, paper_name, group=Path()):
    directory = runs / group
    directory.mkdir(parents=True, exist_ok=True)
    siblings = (runs.parent / root / group for root in ("workspace", "reviews"))
    return allocate(directory, siblings, paper_name + "-")


def mark(archive, **updates):
    path = archive / "stage.json"
    meta = json.loads(path.read_text()) if path.is_file() else {}
    save_json(path, meta | updates)


def initialize(archive, parent, runs):
    relative = archive.relative_to(runs)
    labels = dict(zip(("subject", "subsubject"), relative.parent.parent.parts))
    mark(archive, family=archive.parent.name, round=archive.name, parent_round=parent, status="preparing", **labels)
    products = runs.parent / "workspace" / relative
    products.mkdir(parents=True)
    workspace = archive / "initial-workspace"
    shutil.copytree(ROOT / "reference/duan-thesis", workspace / "seed/reference/duan-thesis")
    (workspace / "work").mkdir(parents=True)
    (workspace / "output/task").mkdir(parents=True)
    (products / "work").mkdir()
    prompt = "refine-task.md" if parent else "paper-to-task.md"
    shutil.copy2(ROOT / "prompts" / prompt, archive / "prompt.md")
    shutil.copy2(archive / "prompt.md", workspace / "instruction.md")
    return workspace, products


def prepare(paper, runs, support=ROOT, *, group=Path()):
    for name in ("paper.pdf", "paper-card.md"):
        if not (paper / name).is_file():
            raise FileNotFoundError(paper / name)
    runs = runs.resolve()
    if runs.name in {"workspace", "reviews"}:
        raise ValueError("--runs-dir must be distinct from workspace and reviews.")
    runs.mkdir(parents=True, exist_ok=True)
    archive = allocate_archive(runs, paper.resolve().name, group) / "r000"
    archive.mkdir()
    workspace, products = initialize(archive, None, runs)
    shutil.copytree(support / ".claude/skills/create-task", workspace / ".claude/skills/create-task")
    seed = workspace / "seed"
    (seed / "rubrics").mkdir(parents=True)
    shutil.copy2(support / "rubrics/terminal-bench-science.toml", seed / "rubrics")
    (seed / "paper").mkdir()
    for name in ("paper.pdf", "paper-card.md"):
        shutil.copy2(paper / name, seed / "paper")
    (products / "output/task").mkdir(parents=True)
    mark(archive, status="prepared")
    return archive, products


def source_stage(runs, selector, *, group=Path()):
    parts = selector.split("/")
    if len(parts) == 1:
        parts.append("r000")
    if (len(parts) != 2 or not parts[0] or parts[0] in (".", "..")
            or not re.fullmatch(r"r[0-9]{3,}", parts[1])):
        raise ValueError("--from expects FAMILY or FAMILY/rNNN")
    family, number = parts
    family_path = group / family
    relative = family_path / number
    # Flat pre-round archives remain readable as the original r000.
    if number == "r000" and not (runs / relative).exists() and (runs / family_path / "initial-workspace").is_dir():
        relative = family_path
    archive = runs / relative
    products = runs.parent / "workspace" / relative
    if not (products / "output/task").is_dir() or not archive.is_dir():
        raise ValueError(f"Stage does not exist: {selector}")
    return archive, products, runs.parent / "reviews" / relative


def prepare_refinement(runs, family, parent, task, report, *, group=Path(), execution=None, rollout=None):
    for path in task.rglob("*"):
        if path.is_symlink() and not path.resolve(strict=True).is_relative_to(task.resolve()):
            raise ValueError(f"External symlink in parent task: {path}")
    siblings = [runs.parent / root / group / family for root in ("workspace", "reviews")]
    archive = allocate(runs / group / family, siblings, "r")
    workspace, products = initialize(archive, parent, runs)
    inputs = workspace / "input"
    shutil.copytree(task, inputs / "task")
    save_json(inputs / "report.json", findings(report))
    if execution is not None:
        compact_execution(execution, inputs / "oracle-nop")
    if rollout is not None:
        evidence = inputs / "rollout"
        evidence.mkdir()
        for name in ("summary.json", "trial-1.jsonl", "trial-2.jsonl", "trial-3.jsonl", "trial-4.jsonl"):
            shutil.copy2(rollout / name, evidence)
        prompt = (ROOT / "prompts/difficulty-refine.md").read_text()
        with (archive / "prompt.md").open("a") as stream:
            stream.write("\n" + prompt)
        shutil.copy2(archive / "prompt.md", workspace / "instruction.md")
        summary = json.loads((rollout / "summary.json").read_text())
        mark(archive, mode="difficulty-refine", rollout_run_id=summary["run_id"],
             parent_mean_at_4=summary["mean_at_4"], direction=summary["direction"])
    shutil.copytree(inputs / "task", workspace / "output/task", dirs_exist_ok=True)
    shutil.copytree(inputs / "task", products / "output/task")
    mark(archive, status="prepared")
    return archive, products
