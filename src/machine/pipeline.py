"""Callable entry point for generation, quality repair and difficulty calibration."""
from argparse import Namespace
from pathlib import Path
import re

from .stages import ROOT


DEFAULT_REVIEW_REPAIRS = 4


def run_full_loop(paper, *, subject=None, subsubject=None, cf_folder=None,
                  max_rounds=DEFAULT_REVIEW_REPAIRS, max_difficulty_rounds=3, runs_dir=ROOT / "runs",
                  support_root=ROOT, cf_cli="cf", image="paper-task-agent:local",
                  settings=Path.home() / ".claude/settings.json"):
    """Run one paper synchronously and return final stage metadata and absolute paths."""
    from .__main__ import launch_paper

    for limit in (max_rounds, max_difficulty_rounds):
        if type(limit) is not int or limit < 0:
            raise ValueError("Round limits must be nonnegative integers")
    if cf_folder is not None and not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", cf_folder):
        raise ValueError("Invalid CF folder name")
    return launch_paper(Namespace(
        paper=Path(paper), subject=subject, subsubject=subsubject, cf_folder=cf_folder,
        max_rounds=max_rounds, max_difficulty_rounds=max_difficulty_rounds,
        runs_dir=Path(runs_dir), support_root=Path(support_root), cf_cli=str(cf_cli),
        image=image, settings=Path(settings), prepare_only=False, full_loop=True,
        difficulty_only=False))
