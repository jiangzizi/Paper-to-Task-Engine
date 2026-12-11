import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from src.machine.execution import collect_execution, execution_artifact
from src.machine.stages import prepare, prepare_refinement


class ExecutionTest(unittest.TestCase):
    def test_selection_and_path_safety(self):
        for name in ("task/id/oracle-nop-attempts.json",
                     "task/id/retries/oracle-nop/attempt-2/build/agent/build.log",
                     "task/id/oracle-nop/job/trial/verifier/test-stderr.txt",
                     "task/id/oracle-nop/job/trial/verifier/ctrf.json",
                     "task/id/oracle-nop/job/trial/exception.txt"):
            self.assertTrue(execution_artifact(name), name)
        for name in ("task/id/rubrics/job/trial/trial.log",
                     "task/id/oracle-nop/job/trial/artifacts/app/result.json",
                     "task/id/oracle-nop/task/task/tests/test.py",
                     "task/id/oracle-nop/job/lock.json"):
            self.assertFalse(execution_artifact(name), name)
        for name in ("../escape", "/absolute", "oracle-nop/../../escape"):
            with self.assertRaises(ValueError):
                execution_artifact(name)

    def test_download_cache_and_workspace_snapshot(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            paper = root / "paper"
            paper.mkdir()
            for name in ("paper.pdf", "paper-card.md"):
                (paper / name).write_text("fixture")
            archive, products = prepare(paper, root / "runs")
            (archive / "cf-review.log").write_text("RUN_ID=run-test\n")
            report = {"state": "done", "report": {"runs": [{"agent": "oracle", "reward": 0}],
                      "checks": [{"name": "oracle-nop", "status": "failed", "details": ["oracle failed"]}]}}
            files = {
                "group/id/oracle-nop/job/trial/result.json": json.dumps({
                    "config": {"agent": {"name": "oracle"}}, "trial_name": "trial"}),
                "group/id/oracle-nop/job/trial/verifier/test-stdout.txt": "AssertionError: missing build.sh\n",
            }
            listing = json.dumps({"files": [{"path": p, "bytes": len(v)} for p, v in files.items()]})

            def download(command, **kwargs):
                Path(command[-1]).write_text(files[command[3]])

            dest = root / "reviews/parent"
            with patch("subprocess.check_output", return_value=listing), \
                    patch("subprocess.run", side_effect=download):
                evidence = collect_execution(archive, dest, report)
            index = json.loads((evidence / "index.json").read_text())
            self.assertEqual(index["files"][0]["agent"], "oracle")
            with patch("subprocess.check_output") as fetch:
                self.assertEqual(collect_execution(archive, dest, report, offline=True), evidence)
                fetch.assert_not_called()
            child, _ = prepare_refinement(root / "runs", archive.parent.name, "r000",
                                           products / "output/task", report, execution=evidence)
            snapshot = child / "initial-workspace/input/oracle-nop"
            log = snapshot / "oracle.log"
            self.assertIn("AssertionError: missing build.sh", log.read_text())
            self.assertEqual(sorted(p.name for p in snapshot.iterdir()),
                             ["nop.log", "oracle.log", "summary.json"])
            (evidence / index["files"][0]["path"]).unlink()
            self.assertIn("AssertionError: missing build.sh", log.read_text())
            with self.assertRaisesRegex(ValueError, "Fetch execution logs online"):
                collect_execution(archive, dest, report, offline=True)
            (evidence / "index.json").unlink()
            with patch("subprocess.check_output", return_value=listing), \
                    patch("subprocess.run", side_effect=subprocess.CalledProcessError(1, "cf artifact")), \
                    self.assertRaises(subprocess.CalledProcessError):
                collect_execution(archive, dest, report)
            self.assertFalse((evidence / "index.json").exists())
