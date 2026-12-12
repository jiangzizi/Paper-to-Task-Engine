import json
from pathlib import Path
from subprocess import CompletedProcess
import tempfile
import unittest
from unittest.mock import patch

from src.machine.__main__ import main
from src.machine.pipeline import run_full_loop
from src.machine.difficulty import collect_rollout, compact_trace, rollout_summary
from src.machine.stages import mark, prepare
from src.machine.reviews import save_json


def results(rewards):
    trials = [{"index": i, "reward": reward} for i, reward in enumerate(rewards, 1)]
    return {"state": "running", "report": {"tasks": [
        {"kind": "rollout", "task_id": "wave/paper", "n": 4, "trials": trials,
         "mean_at_n": sum(rewards) / 4}]}}


class DifficultyTest(unittest.TestCase):
    def test_single_task_report(self):
        batch = results([0, 1, 0, 1])
        single = {"state": "done", "report": batch["report"]["tasks"][0]}
        self.assertEqual(rollout_summary(single, "wave/paper"), rollout_summary(batch, "wave/paper"))
        with self.assertRaisesRegex(ValueError, "Expected one rollout"):
            rollout_summary(single, "wave/another-paper")

    def test_selection(self):
        for count in range(5):
            summary = rollout_summary(results([1] * count + [0] * (4 - count)), "wave/paper")
            if count in (0, 4):
                self.assertEqual(summary["direction"], "harder" if count else "easier")
            else:
                self.assertIsNone(summary["direction"])
        with self.assertRaises(ValueError):
            rollout_summary(results([0] * 3), "wave/paper")
        for update in ({"error": "timeout"}, {"index": 2}, {"reward": None}, {"reward": 0.5}):
            data = results([0] * 4)
            data["report"]["tasks"][0]["trials"][0].update(update)
            with self.assertRaises(ValueError):
                rollout_summary(data, "wave/paper")

    def test_workspace(self):
        trace = {"steps": [{"source": "user", "message": "Solve this."},
                           {"source": "agent", "step_id": 2, "reasoning_content": "private",
                            "tool_calls": [{"function_name": "Bash", "arguments": {"command": "ls"}}],
                            "observation": {"results": [{"content": "x" * 5000 + "failure"}]}}]}
        with self.assertRaisesRegex(ValueError, "does not match"):
            compact_trace(trace, "Another task")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            paper = root / "paper"
            paper.mkdir()
            for name in ("paper.pdf", "paper-card.md"):
                (paper / name).write_text("fixture")
            archive, products = prepare(paper, root / "runs")
            (archive / "cf-submit.log").write_text("TASK_ID=wave/paper\n")
            instruction = products / "output/task/instruction.md"
            instruction.write_text("<!-- harbor-canary GUID abc -->\nSolve this.")
            report = {"state": "done", "report": {"checks": [
                {"name": "rubrics", "ladder_check": {"passed": True}}]}}
            save_json(root / "reviews/paper-001/r000/report.json", report)
            args = ["machine", "difficulty-refine", "--from", "paper-001/r000",
                    "--runs-dir", str(root / "runs"), "--run-id", "run-123", "--prepare-only"]
            responses = [json.dumps(results([0] * 4))] + [json.dumps(trace)] * 4
            with patch("sys.argv", args), patch("subprocess.check_output", side_effect=responses) as cf:
                main()
            self.assertEqual([call.args[0][-1] for call in cf.call_args_list[1:]], list("1234"))
            child = archive.parent / "r001"
            workspace = child / "initial-workspace"
            folder = workspace / "input/rollout"
            self.assertEqual(len(list(folder.iterdir())), 5)
            self.assertEqual(json.loads((folder / "summary.json").read_text())["direction"], "easier")
            record = (folder / "trial-1.jsonl").read_text()
            self.assertIn("failure", record)
            self.assertIn("truncated", record)
            self.assertNotIn("private", record)
            self.assertIn("mean@4", (workspace / "instruction.md").read_text())
            self.assertTrue((workspace / "input/report.json").is_file())
            self.assertEqual((workspace / "output/task/instruction.md").read_text(), instruction.read_text())
            self.assertFalse((workspace / "output/task/rollout").exists())

    def test_partial_trace_requires_matching_receipt(self):
        data = results([0] * 4)
        for trial in data["report"]["tasks"][0]["trials"]:
            trial["trace"] = "/agent/claude-code.partial.jsonl"
        summary = dict(rollout_summary(data, "wave/paper"), run_id="run-source")
        content = [{"type": "thinking", "thinking": "private"},
                   {"type": "tool_use", "name": "Bash", "input": {"command": "ls"}}]
        raw = json.dumps({"type": "assistant", "message": {"content": content}}).encode() + b"\n[incomplete"
        with tempfile.TemporaryDirectory() as tmp, patch("subprocess.check_output", return_value=raw):
            root = Path(tmp)
            (root / "instruction.md").write_text("Solve this.")
            (root / "cf-submit.log").write_text("TASK_ID=wave/paper\n")
            (root / "cf-rollout.log").write_text("RUN_ID=run-another\n")
            with self.assertRaisesRegex(ValueError, "saved rollout"):
                collect_rollout(root, root, summary, "cf", archive=root)
            (root / "cf-rollout.log").write_text("RUN_ID=run-source\n")
            evidence = collect_rollout(root, root, summary, "cf", archive=root)
            for path in evidence.glob("*.jsonl"):
                self.assertEqual(json.loads(path.read_text())["name"], "Bash")
                self.assertNotIn("private", path.read_text())


class DifficultyLoopTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        paper = root / "paper"
        paper.mkdir()
        for name in ("paper.pdf", "paper-card.md"):
            (paper / name).write_text("fixture")
        archive, products = prepare(paper, root / "runs")
        self.family = archive.parent
        (archive / "cf-submit.log").write_text("TASK_ID=wave/paper\n")
        (products / "output/task/instruction.md").write_text("Solve this.")
        save_json(root / "reviews/paper-001/r000/report.json", self.report(True))
        self.args = ["machine", "difficulty-refine", "--runs-dir", str(root / "runs"),
                     "--from", "paper-001/r000", "--run-id", "run-0"]
        self.reviews = []
        self.scores = [0, 0, 0, 0]
        self.calls = []
        self.rollouts = 0
        self.review_count = 0

    @staticmethod
    def report(passed):
        return {"state": "done", "report": {"checks": [
            {"name": "rubrics", "ladder_check": {"passed": passed}}]}}

    def cf(self, command, **kwargs):
        self.calls.append(command[1])
        if command[1] == "submit":
            if self.review_count or "paper-001" in command[2]:
                self.assertIn("--replace", command)
            else:
                self.assertNotIn("--replace", command)
            return b"TASK_ID=wave/paper\n"
        if command[1] == "review":
            self.assertIn("format,oracle-nop,ngrams,rubrics", command)
            self.review_count += 1
            return CompletedProcess(command, 0, stdout=b"RUN_ID=run-review\n")
        if command[1] == "rollout":
            self.assertEqual(command[2:], ["wave/paper", "--n", "4", "--detach", "--k8s"])
            self.rollouts += 1
            return f"RUN_ID=run-{self.rollouts}\n".encode()
        if command[1] == "trace":
            return json.dumps({"steps": [{"source": "user", "message": "Solve this."},
                                         {"source": "agent", "message": command[2]}]}).encode()
        self.assertEqual(command[1], "results")
        if command[2] == "run-review":
            return json.dumps(self.report(self.reviews.pop(0) if self.reviews else True)).encode()
        count = self.scores[int(command[2].split("-")[1])]
        return json.dumps(dict(results([1] * count + [0] * (4 - count)), state="done")).encode()

    def pipeline(self, *extra):
        def author(archive, products, args):
            mark(archive, status="authored")
        with patch("sys.argv", self.args + list(extra)), patch("src.machine.__main__.author", author), \
                patch("subprocess.check_output", self.cf), patch("subprocess.run", self.cf):
            main()

    def test_repairs_then_rolls_out_latest_task_and_stops_on_mixed(self):
        self.reviews = [False, True, True]
        self.scores = [0, 4, 2]
        self.pipeline("--max-rounds", "1")
        self.assertEqual([x for x in self.calls if x in ("review", "rollout")],
                         ["review", "review", "rollout", "review", "rollout"])
        self.assertFalse((self.family / "r001/cf-rollout.log").exists())
        self.assertFalse((self.family / "r002/initial-workspace/input/rollout").exists())
        evidence = self.family / "r003/initial-workspace/input/rollout"
        self.assertEqual(len(list(evidence.iterdir())), 5)
        self.assertIn("run-1", (evidence / "trial-1.jsonl").read_text())
        meta = json.loads((self.family / "r003/stage.json").read_text())
        self.assertEqual((meta["direction"], meta["difficulty_status"], meta["mean_at_4"]),
                         ("harder", "calibrated", 0.5))

    def test_explicit_rollout_resume_preserves_adjustment_count(self):
        mark(self.family / "r000", difficulty_round=3)
        self.pipeline()
        self.assertEqual(self.calls, ["results"])
        meta = json.loads((self.family / "r000/stage.json").read_text())
        self.assertEqual((meta["difficulty_round"], meta["difficulty_status"]), (3, "limit_reached"))

    def test_last_allowed_adjustment_can_succeed(self):
        self.scores = [0, 0, 4, 2]
        self.pipeline()
        meta = json.loads((self.family / "r003/stage.json").read_text())
        self.assertEqual((meta["difficulty_round"], meta["difficulty_status"]), (3, "calibrated"))
        self.assertEqual([x for x in self.calls if x in ("review", "rollout")], ["review", "rollout"] * 3)

    def test_default_limit_and_resume(self):
        self.pipeline()
        self.assertEqual((self.rollouts, self.calls.count("trace")), (3, 12))
        meta = json.loads((self.family / "r003/stage.json").read_text())
        self.assertEqual(meta["difficulty_status"], "limit_reached")
        self.args = self.args[:-3] + ["paper-001/r003"]
        self.calls.clear()
        self.pipeline()
        self.assertEqual(self.calls, [])

    def test_review_limit_blocks_rollout(self):
        self.reviews = [False, False]
        self.pipeline("--max-rounds", "1")
        self.assertEqual((self.review_count, self.rollouts), (2, 0))

    def test_no_authoring_for_zero_budget_or_mixed_parent(self):
        self.pipeline("--max-difficulty-rounds", "0")
        self.scores = [1]
        self.pipeline()
        self.assertEqual(self.calls, ["results", "results"])

    def test_resume_interrupted_poll_without_resubmitting(self):
        with patch("src.machine.difficulty.poll_results", side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                self.pipeline("--max-difficulty-rounds", "1")
        self.args = self.args[:-3] + ["paper-001/r001"]
        self.calls.clear()
        self.pipeline("--max-difficulty-rounds", "1")
        self.assertEqual(self.calls, ["results"])
        self.assertEqual(self.rollouts, 1)

    def test_cancelled_rollout_cannot_trigger_adjustment(self):
        with patch("src.machine.difficulty.poll_results", return_value={"state": "cancelled"}):
            with self.assertRaisesRegex(ValueError, "cancelled"):
                self.pipeline()
        self.assertEqual((self.review_count, self.rollouts), (1, 1))
        self.assertFalse((self.family / "r002").exists())


    def full_loop(self, *extra, api=False, **options):
        runs = self.family.parent
        def author(archive, products, args):
            (products / "output/task/instruction.md").write_text("Solve this.")
            mark(archive, status="authored")
        with patch("src.machine.__main__.author", author), patch("subprocess.check_output", self.cf), \
                patch("subprocess.run", self.cf):
            if api:
                return run_full_loop(runs.parent / "paper", runs_dir=runs, cf_folder="wave", **options)
            argv = ["machine", str(runs.parent / "paper"), "--runs-dir", str(runs),
                    "--cf-folder", "wave", "--full-loop", *extra]
            with patch("sys.argv", argv):
                return main()

    def test_full_loop_repairs_before_initial_and_second_rollouts(self):
        self.reviews = [False, True, False, True]
        self.scores = [0, 0, 2]
        result = self.full_loop("--max-rounds", "1", "--max-difficulty-rounds", "1")
        self.assertEqual([x for x in self.calls if x in ("review", "rollout")],
                         ["review", "review", "rollout", "review", "review", "rollout"])
        self.assertEqual((result["round"], result["difficulty_status"], result["mean_at_4"]),
                         ("r003", "calibrated", 0.5))
        self.assertEqual(result["difficulty_round"], 1)
        self.assertTrue(Path(result["task_path"]).is_dir())

    def test_api_initial_rollout_and_zero_adjustment_budget(self):
        self.scores = [0, 4]
        result = self.full_loop(api=True, max_difficulty_rounds=0)
        self.assertEqual((result["status"], result["difficulty_status"]), ("passed", "limit_reached"))
        self.assertEqual((result["difficulty_round"], result["mean_at_4"]), (0, 1))
        self.assertEqual((self.rollouts, self.calls.count("trace")), (1, 0))

    def test_api_review_limit_does_not_start_rollout(self):
        self.reviews = [False]
        result = self.full_loop(api=True, max_rounds=0)
        self.assertEqual(result["status"], "limit_reached")
        self.assertEqual(self.rollouts, 0)

    def test_resume_initial_rollout(self):
        self.scores = [0, 1]
        with patch("src.machine.difficulty.poll_results", side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                self.full_loop()
        self.calls.clear()
        self.args = self.args[:-3] + ["paper-002/r000", "--full-loop"]
        self.args[1] = "refine"
        self.pipeline()
        self.assertEqual(self.calls, ["results"])
        stage = self.family.parent / "paper-002/r000/stage.json"
        self.assertEqual(json.loads(stage.read_text())["difficulty_status"], "calibrated")

    def test_batch_calibrates_each_paper_in_one_wave(self):
        import shutil
        root = self.family.parent.parent
        cluster = root / "cluster-engineering"
        for name in ("first", "second"):
            shutil.copytree(root / "paper", cluster / "air" / name)
        argv = ["machine", "batch", str(cluster), "--full-loop", "--runs-dir", str(root / "runs")]
        with patch("sys.argv", argv), patch("src.machine.__main__.run"), \
                patch("src.machine.__main__.allocate_wave", return_value="wave") as allocate, \
                patch("src.machine.__main__.review", return_value=self.report(True)), \
                patch("src.machine.__main__.run_rollout", return_value={"mean_at_4": 0.5, "run_id": "run-1"}) as rollout:
            main()
        allocate.assert_called_once_with("engineering")
        self.assertEqual({call.args[0].parent.name for call in rollout.call_args_list},
                         {"first-001", "second-001"})

    def test_full_loop_prepare_only_stays_offline(self):
        runs = self.family.parent
        argv = ["machine", str(runs.parent / "paper"), "--runs-dir", str(runs),
                "--subject", "science", "--full-loop", "--prepare-only"]
        with patch("sys.argv", argv), patch("src.machine.__main__.allocate_wave") as allocate, \
                patch("src.machine.__main__.run") as run, patch("src.machine.__main__.review") as review, \
                patch("src.machine.__main__.run_rollout") as rollout:
            main()
        for operation in (allocate, run, review, rollout):
            operation.assert_not_called()
        stage = runs / "science/paper-001/r000/stage.json"
        self.assertEqual(json.loads(stage.read_text())["status"], "prepared")

    def test_ordinary_generation_stops_after_review(self):
        runs = self.family.parent
        argv = ["machine", str(runs.parent / "paper"), "--runs-dir", str(runs), "--cf-folder", "wave"]
        with patch("sys.argv", argv), patch("src.machine.__main__.run"), \
                patch("src.machine.__main__.review", return_value=self.report(True)) as review, \
                patch("src.machine.__main__.run_rollout") as rollout:
            main()
        review.assert_called_once()
        rollout.assert_not_called()
