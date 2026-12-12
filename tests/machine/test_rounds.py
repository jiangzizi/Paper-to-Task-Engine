import json
import subprocess
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from src.machine.__main__ import main
from src.machine.reviews import findings, ladder_passed, review
from src.machine.stages import prepare, prepare_refinement, source_stage


def report(passed):
    return {"state": "done", "passed": False, "report": {"checks": [
        {"name": "rubrics", "status": "failed", "ladder_check": {"passed": passed},
         "details": ["private duplicate"], "criteria": [
             {"name": "scope", "outcome": "fail", "explanation": "P0 failed. Check the field."},
             {"name": "verifiable", "outcome": "pass", "explanation": "OK"}]},
        {"name": "format", "status": "failed", "details": ["Missing field."]}]}}


class RoundsTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.runs = self.root / "runs"
        self.paper = self.root / "paper"
        self.paper.mkdir()
        for name in ("paper.pdf", "paper-card.md"):
            (self.paper / name).write_text(name)

    def test_batch_shares_one_wave_and_refine_replaces_paper(self):
        import shutil

        cluster = self.root / "cluster-engineering"
        for field, paper in [("water", "first-paper"), ("air", "second-paper")]:
            shutil.copytree(self.paper, cluster / field / paper)
        with patch("src.machine.__main__.allocate_wave", return_value="engineering-wave-000") as allocate, \
                patch("src.machine.__main__.run"), \
                patch("src.machine.__main__.review", return_value=report(True)), \
                patch("sys.argv", ["machine", "batch", str(cluster), "--runs-dir", str(self.runs)]):
            main()
        allocate.assert_called_once_with("engineering")
        parents = sorted(self.runs.glob("engineering/*/*/r000"))
        self.assertEqual(len(parents), 2)
        for parent in parents:
            self.assertEqual(json.loads((parent / "stage.json").read_text())["cf_folder"], "engineering-wave-000")
        parent = parents[0]
        family = parent.parent.name
        group = parent.relative_to(self.runs).parent.parent
        filename = family.rsplit("-", 1)[0]
        target = "engineering-wave-000/" + filename
        (parent / "cf-submit.log").write_text("TASK_ID=" + target + "\n")
        (parent / "cf-review.log").write_text("RUN_ID=original\n")
        receipt = subprocess.CompletedProcess([], 0, stdout=b"RUN_ID=refined\n")
        with patch("src.machine.__main__.allocate_wave") as allocate, patch("src.machine.__main__.run"), \
                patch("subprocess.run", return_value=receipt), patch("subprocess.check_output", side_effect=[
                    json.dumps(report(False)).encode(), ("TASK_ID=" + target).encode(),
                    json.dumps(report(True)).encode()]) as cf, \
                patch("sys.argv", ["machine", "refine", "--from", family + "/r000", "--subject", group.parts[0],
                                   "--subsubject", group.parts[1], "--runs-dir", str(self.runs), "--max-rounds", "1"]):
            main()
        allocate.assert_not_called()
        submit = cf.call_args_list[1].args[0]
        self.assertEqual(submit[1], "submit")
        self.assertEqual(submit[3:], ["--folder", "engineering-wave-000", "--name", filename, "--replace"])
        self.assertEqual((parent / "cf-review.log").read_text(), "RUN_ID=original\n")

    def test_wave_allocation_skips_concurrently_reserved_number(self):
        from unittest.mock import MagicMock
        from src.machine.reviews import allocate_wave

        client = MagicMock()
        client.get.return_value.json.return_value = [{"name": "earth-wave-008"}, {"name": "air-wave-999"}]
        client.post.side_effect = [MagicMock(status_code=409), MagicMock(status_code=200)]
        with patch("cosmosforge.client.config.load_config"), patch("cosmosforge.client.cli._client") as connect:
            connect.return_value.__enter__.return_value = client
            self.assertEqual(allocate_wave("earth"), "earth-wave-010")
        self.assertEqual([c.kwargs["data"]["name"] for c in client.post.call_args_list],
                         ["earth-wave-009", "earth-wave-010"])

    def test_filter(self):
        self.assertEqual(findings(report(False)), {"findings": [
            {"check": "format", "outcome": "failed", "feedback": "Missing field."},
            {"check": "rubrics", "criterion": "scope", "outcome": "fail", "feedback": "Check the field."},
            {"check": "rubrics", "criterion": "verifiable", "outcome": "pass", "feedback": "OK"}]})
        for value in (None, "false"):
            with self.assertRaises(ValueError):
                ladder_passed(report(value))

    def test_auto_limit_branch_and_cache(self):
        def author_task(archive, products, *args):
            (products / "output/task/proof").write_text(archive.name)

        def fake_review(archive, products, folder, **kwargs):
            dest = kwargs["destination"]
            dest.mkdir(parents=True, exist_ok=True)
            data = report(archive.name == "r005")
            (dest / "report.json").write_text(json.dumps(data))
            return data

        scope = ["--cf-folder", "science", "--subject", "engineering", "--subsubject", "fluids"]
        args = ["machine", str(self.paper), "--runs-dir", str(self.runs), *scope]
        family = self.runs / "engineering/fluids/paper-001"
        with patch("src.machine.__main__.run", side_effect=author_task), \
                patch("src.machine.__main__.review", side_effect=fake_review):
            with patch("sys.argv", args):
                main()
            self.assertEqual(sorted(p.name for p in family.iterdir()), ["r000", "r001", "r002", "r003", "r004"])
            stage = json.loads((family / "r004/stage.json").read_text())
            self.assertEqual((stage["subject"], stage["subsubject"]), ("engineering", "fluids"))
            self.assertTrue((self.root / "reviews/engineering/fluids/paper-001/r004/report.json").is_file())
            self.assertTrue((self.root / "workspace/engineering/fluids/paper-001/r004/output/task/proof").is_file())
            self.assertEqual((stage["status"], stage["parent_round"]), ("limit_reached", "r003"))
            snapshot = family / "r004/initial-workspace"
            self.assertTrue((snapshot / "seed/reference/duan-thesis/instruction.md").is_file())
            for relative in ("input/task/proof", "output/task/proof"):
                self.assertEqual((snapshot / relative).read_text(), "r003")
            self.assertEqual(json.loads((snapshot / "input/report.json").read_text()), findings(report(False)))
            with patch("sys.argv", ["machine", "refine", "--from", "paper-001/r000",
                                    "--runs-dir", str(self.runs), "--max-rounds", "5", *scope]):
                main()
            latest = json.loads((family / "r005/stage.json").read_text())
            self.assertEqual((latest["parent_round"], latest["status"]), ("r000", "passed"))
            self.assertFalse((family / "r006").exists())
        with patch("sys.argv", ["machine", "refine", "--from", "paper-001/r005",
                                "--runs-dir", str(self.runs), *scope]), patch("subprocess.check_output") as cf:
            main()
            cf.assert_not_called()

    def test_subject_numbering_and_labels(self):
        from src.machine.stages import classification
        for subject in ("fluid-mechanics", "physics", "fluid-mechanics"):
            args = ["machine", str(self.paper), "--runs-dir", str(self.runs),
                    "--subject", subject, "--prepare-only"]
            with patch("sys.argv", args):
                main()
        self.assertEqual(sorted(p.name for p in (self.runs / "fluid-mechanics").iterdir()),
                         ["paper-001", "paper-002"])
        self.assertTrue((self.runs / "physics/paper-001/r000/stage.json").is_file())
        for labels in ((None, "fluids"), ("..", None), ("fluids", "/tmp")):
            with self.assertRaises(ValueError):
                classification(*labels)

    def test_legacy_parent_and_monotonic_round_ids(self):
        archive, products = prepare(self.paper, self.runs)
        archive.rename(archive.with_name("old"))
        for child in archive.with_name("old").iterdir():
            child.rename(archive.parent / child.name)
        archive.with_name("old").rmdir()
        (products / "output").rename(products.parent / "output")
        family = archive.parent.name
        old, parent, dest = source_stage(self.runs, family + "/r000")
        self.assertEqual((old, parent, dest), (archive.parent, products.parent, self.root / "reviews" / family))
        (dest / "r009").mkdir(parents=True)
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(max_workers=3) as pool:
            rounds = list(pool.map(lambda _: prepare_refinement(self.runs, family, "r000",
                               parent / "output/task", report(False))[0].name, range(3)))
        self.assertEqual(sorted(rounds), ["r010", "r011", "r012"])

    def test_resume_pending_review_without_duplicate_upload(self):
        archive, products = prepare(self.paper, self.runs)
        (archive / "cf-review.log").write_text("RUN_ID=existing\n")
        with patch("subprocess.check_output", return_value=json.dumps(report(True)).encode()) as cf:
            self.assertTrue(ladder_passed(review(archive, products, "default")))
            cf.assert_called_once_with(["cf", "results", "existing", "--details", "--output", "json"], stderr=subprocess.PIPE)

    def test_terminal_execution_error_retries_existing_upload_once(self):

        archive, products = prepare(self.paper, self.runs)
        config = products / "output/task/task.toml"
        config.write_text('[verifier.environment]\nnetwork_mode="allowlist"\nallowed_hosts=["example.org"]\n')
        (archive / "cf-review.log").write_text("RUN_ID=first\n")
        (archive / "cf-submit.log").write_text("TASK_ID=default/paper-001-r000\n")
        failure = b'{"state":"done","error":1,"report":{}}'
        receipt = subprocess.CompletedProcess([], 1, stdout=b"RUN_ID=second\n")
        with patch("subprocess.run", return_value=receipt) as launch, \
                patch("subprocess.check_output", side_effect=[
                    failure, failure]) as cf:
            result = review(archive, products, "default")
        self.assertEqual(result["error"], 1)
        launch.assert_called_once()
        commands = [args.args[0] for args in cf.call_args_list]
        self.assertEqual([cmd[1] for cmd in commands], ["results", "results"])
        self.assertEqual(commands[0][2], "first")
        self.assertEqual(commands[1][2], "second")


    def test_review_error_retries_same_upload_and_resumes_new_run(self):
        archive, products = prepare(self.paper, self.runs)
        (products / "output/task/task.toml").write_text(
            '[environment]\nnetwork_mode="public"\n[verifier.environment]\nnetwork_mode="no-network"\n')
        destination = self.root / "reviews/paper-001/r000"
        destination.mkdir(parents=True)
        (destination / "report.json").write_text('{"state":"error","meta":{"task_id":"old/upload"}}')
        (archive / "cf-review.log").write_text("RUN_ID=old\n")
        receipt = subprocess.CompletedProcess([], 0, stdout=b"RUN_ID=new\n")
        with patch("subprocess.run", return_value=receipt) as start, \
                patch("subprocess.check_output", side_effect=OSError("interrupted")), self.assertRaises(OSError):
            review(archive, products, "default")
        self.assertIn("old/upload", start.call_args.args[0])
        with patch("subprocess.run") as start, \
                patch("subprocess.check_output", return_value=json.dumps(report(False)).encode()) as fetch:
            self.assertFalse(ladder_passed(review(archive, products, "default")))
        start.assert_not_called()
        fetch.assert_called_once_with(["cf", "results", "new", "--details", "--output", "json"], stderr=subprocess.PIPE)
        self.assertEqual(len(list(destination.glob("attempts/*/report.json"))), 1)
