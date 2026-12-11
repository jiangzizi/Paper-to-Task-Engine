import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from src.machine.__main__ import main
from src.machine.execution import collect_execution, compact_execution
from src.machine.reviews import build_failures, findings, ladder_passed, review
from src.machine.stages import prepare


def failed_build():
    return {"state": "done", "error": 1, "report": None, "tasks": [{
        "state": "error", "error": "oracle-nop: Environment preparation failed (exit 1); see "
        "/data/cosmosforge/runs/run-build/harbor/task/id/build/verifier/build-overseas.log"}]}


class BuildFailuresTest(unittest.TestCase):
    def test_build_failure_is_refinable_but_unrelated_errors_are_not(self):
        self.assertFalse(ladder_passed(failed_build()))
        self.assertEqual(findings(failed_build())["findings"][0]["check"], "environment-build")
        for report in ({"state": "error", "tasks": [{"error": "SSH connection refused"}]},
                       failed_build() | {"state": "running"},
                       failed_build() | {"state": "cancelled"}):
            self.assertFalse(build_failures(report))
            with self.assertRaises(ValueError):
                ladder_passed(report)

    def test_build_failure_does_not_retry_and_cached_result_is_reused(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            archive = root / "runs/family/r000"
            archive.mkdir(parents=True)
            (archive / "cf-review.log").write_text("RUN_ID=run-build\n")
            destination = root / "reviews/family/r000"
            with patch("subprocess.check_output", return_value=json.dumps(failed_build()).encode()) as fetch, \
                    patch("subprocess.run") as retry:
                self.assertFalse(ladder_passed(review(archive, root / "workspace/family/r000",
                                                     "folder", destination=destination)))
                fetch.assert_called_once()
                retry.assert_not_called()
            with patch("subprocess.check_output") as fetch:
                self.assertFalse(ladder_passed(review(archive, root / "workspace/family/r000",
                                                     "folder", destination=destination)))
                fetch.assert_not_called()

    def test_build_log_reaches_compact_workspace_without_trials(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "cf-review.log").write_text("RUN_ID=run-build\n")
            files = [{"path": "task/id/build/verifier/build-overseas.log", "bytes": 44},
                     {"path": "task/id/build/agent/build-overseas.log", "bytes": 9}]
            def download(command, **kwargs):
                Path(command[-1]).write_text("Dockerfile:14\nno such option: --break-system-packages\n")
            with patch("subprocess.check_output", return_value=json.dumps({"files": files})), \
                    patch("subprocess.run", side_effect=download) as fetch:
                source = collect_execution(root, root / "reviews", failed_build())
                fetch.assert_called_once()
            compact_execution(source, root / "input")
            self.assertIn("no such option", (root / "input/build.log").read_text())
            self.assertEqual(json.loads((root / "input/summary.json").read_text())["trials"], [])
            self.assertIn("No trial details", (root / "input/oracle.log").read_text())

    def test_repeated_build_failures_stop_at_four_refinements(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            paper = root / "paper"
            paper.mkdir()
            for name in ("paper.pdf", "paper-card.md"):
                (paper / name).write_text("fixture")
            args = ["machine", str(paper), "--runs-dir", str(root / "runs"),
                    "--cf-folder", "science", "--max-rounds", "4"]
            with patch("sys.argv", args), patch("src.machine.__main__.run"), \
                    patch("src.machine.__main__.review", return_value=failed_build()), \
                    patch("src.machine.__main__.collect_execution", return_value=None):
                main()
            family = root / "runs/paper-001"
            self.assertEqual(sorted(p.name for p in family.iterdir()),
                             ["r000", "r001", "r002", "r003", "r004"])
            self.assertEqual(json.loads((family / "r004/stage.json").read_text())["status"], "limit_reached")
            report = json.loads((family / "r001/initial-workspace/input/report.json").read_text())
            self.assertEqual(report["findings"][0]["check"], "environment-build")
