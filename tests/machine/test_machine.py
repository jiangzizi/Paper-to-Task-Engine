import io
import json
import os
import subprocess
from pathlib import Path
import tempfile
import unittest
from unittest.mock import MagicMock, call, patch

from src.machine.trace import write_trace
from src.machine.stages import allocate_archive

from src.machine.__main__ import REQUIRED, ROOT, finalize_task, main, prepare, review, run, validate


class MachineTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.paper = self.root / "paper"
        self.paper.mkdir()
        (self.paper / "paper.pdf").write_bytes(b"fixture")
        (self.paper / "paper-card.md").write_text("fixture")

    def prepare(self):
        return prepare(self.paper, self.root / "runs")

    def test_independent_workspaces(self):
        (archive, products), (other, _) = self.prepare(), self.prepare()
        self.assertEqual((archive.parent.name, other.parent.name), ("paper-001", "paper-002"))
        self.assertEqual(products, self.root / "workspace" / archive.parent.name / archive.name)
        self.assertEqual((archive / "prompt.md").read_bytes(), (ROOT / "prompts/paper-to-task.md").read_bytes())
        first, second = archive / "initial-workspace", other / "initial-workspace"
        self.assertNotEqual(first, second)
        self.assertEqual([], list((first / "output/task").iterdir()))
        self.assertTrue((first / ".claude/skills/create-task/SKILL.md").is_file())
        self.assertFalse((first / ".claude/skills/cosmosforge-quick-start").exists())
        self.assertFalse((first / "seed/rubrics/ladder.json").exists())
        rubric = "rubrics/terminal-bench-science.toml"
        self.assertEqual((first / "seed" / rubric).read_bytes(), (ROOT / rubric).read_bytes())
        self.assertTrue((first / "seed/reference/duan-thesis/task.toml").is_file())
        (first / "seed/paper/paper.pdf").write_bytes(b"changed")
        self.assertEqual(b"fixture", (second / "seed/paper/paper.pdf").read_bytes())

    def test_numbering_with_existing_products_and_concurrent_launches(self):
        from concurrent.futures import ThreadPoolExecutor
        runs = self.root / "runs"
        runs.mkdir()
        (runs / "paper-yc5v9jeo").mkdir()
        (self.root / "reviews/paper-007").mkdir(parents=True)
        with ThreadPoolExecutor(max_workers=4) as pool:
            names = list(pool.map(lambda _: allocate_archive(runs, "paper").name, range(4)))
        self.assertEqual(sorted(names), ["paper-008", "paper-009", "paper-010", "paper-011"])
        self.assertEqual(allocate_archive(runs, "another").name, "another-001")

    def test_compact_trace_preserves_tool_pairs(self):
        messages = [
            {"type": "stream_event"}, {"type": "system", "subtype": "thinking_tokens"},
            {"type": "assistant", "session_id": "session", "message": {"content": [
                {"type": "tool_use", "name": "Read", "id": "call", "input": {"path": "p"}}]}},
            {"type": "user", "parent_tool_use_id": None, "uuid": "uuid", "message": {"content": [
                {"type": "tool_result", "tool_use_id": "call", "content": [
                    {"type": "image", "source": {"media_type": "image/png", "data": "bulk"}}]}]}},
        ]
        output = io.StringIO()
        write_trace([json.dumps(m).encode() for m in messages], output)
        call, result = map(json.loads, output.getvalue().splitlines())
        self.assertEqual(call, {"type": "assistant", "content": messages[2]["message"]["content"]})
        self.assertEqual(result, {"type": "user", "content": [
            {"type": "tool_result", "tool_use_id": "call", "content": [
                {"type": "image", "media_type": "image/png"}]}]})

    def test_missing_card(self):
        (self.paper / "paper-card.md").unlink()
        with self.assertRaises(FileNotFoundError):
            self.prepare()

    def test_nested_task_promotion(self):
        _, products = self.prepare()
        task = products / "output/task"
        child = task / "paper-task"
        for name in (*REQUIRED, "environment/data/paper.pdf"):
            path = child / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"fixture")
        (task / "jobs").mkdir()
        (task / "jobs/task.toml").touch()
        source = self.paper / "paper.pdf"
        with self.assertRaisesRegex(ValueError, "found 2"):
            finalize_task(task, source)
        (task / "jobs/task.toml").unlink()
        finalize_task(task, source)
        finalize_task(task, source)
        validate(task, source)
        self.assertFalse((task / "jobs").exists())
        self.assertTrue((task.parent / ".wrapped-task/jobs").is_dir())

    def test_interrupted_agent_retains_streams(self):
        archive, products = self.prepare()

        def fail(command, *, stdin, stdout, stderr):
            self.assertEqual(stdin.read(), (archive / "prompt.md").read_bytes())
            self.assertIn("stream-json", command)
            self.assertNotIn("--include-partial-messages", command)
            scratch = Path(next(arg.removesuffix(":/tmp:rw") for arg in command
                                if arg.endswith(":/tmp:rw")))
            self.assertEqual(scratch.parent, products)
            (scratch / "probe").write_text("temporary data")
            process = MagicMock()
            process.__enter__.return_value = process
            process.stdout = io.BytesIO(b'{"type":"assistant","message":{"content":"working"}}\n')
            process.wait.return_value = 1
            stderr.write(b"agent interrupted")
            return process

        with patch("subprocess.Popen", side_effect=fail), self.assertRaises(subprocess.CalledProcessError):
            run(archive, products, "image", self.paper, self.paper)
        record = json.loads((archive / "trace.jsonl").read_text())
        self.assertEqual(record["content"][0]["text"], "working")
        self.assertEqual((archive / "agent.stderr.log").read_text(), "agent interrupted")
        self.assertEqual(list(products.glob(".agent-tmp-*")), [])

    def test_failed_review_is_archived_after_polling(self):
        archive, products = self.prepare()

        config = products / "output/task/task.toml"
        authored = b'# Author comment\n[environment]\nnetwork_mode = "no-network"\n'
        config.write_bytes(authored)
        responses = [b'TASK_ID=default/paper-001-r000', subprocess.CalledProcessError(1, "cf results"),
                     b'{"state":', b'{"state":"running"}',
                     b'{"state":"done","passed":false,"report":{"checks":[]}}']
        receipt = subprocess.CompletedProcess([], 0, stdout=b"RUN_ID=example\n")
        with patch("subprocess.run", return_value=receipt) as submit_review, patch("time.sleep") as sleep, \
                patch("subprocess.check_output", side_effect=responses) as cf:
            review(archive, products, "default")
        submit_review.assert_called_once()
        self.assertEqual(config.read_bytes(), authored)
        self.assertEqual(sleep.call_args_list, [call(180)] * 3)
        self.assertEqual(cf.call_args_list[1:], [call(["cf", "results", "example", "--details", "--output", "json"], stderr=subprocess.PIPE)] * 4)
        report = self.root / "reviews" / archive.parent.name / archive.name / "report.json"
        self.assertEqual(report.read_bytes(), responses[-1])

    @unittest.skipUnless(os.environ.get("TEST_DOCKER"), "requires the built agent image")
    def test_container_handoff(self):
        settings = self.root / "settings.json"
        settings.write_text("{}")
        agent = self.root / "claude"
        agent.write_text("""#!/bin/sh
set -eu
exec 3>&1
exec 1>&2
test "$(pwd)" = /workspace
test -r /run/claude-settings.json
test -w "$HOME"
mkdir "/tmp/claude-$(id -u)"
echo scratch > "/tmp/claude-$(id -u)/probe"
python3 -c 'import os; assert os.stat("/tmp").st_dev == os.stat("/workspace/work").st_dev'
test ! -w seed/paper/paper.pdf
test ! -w /workspace/instruction.md
cmp - /workspace/instruction.md
python3 -c 'import numpy, scipy, pandas, matplotlib, sympy, pymupdf, fitz'
pdftotext -v
if command -v cf; then exit 1; fi
test -z "${CF_REVIEW_FOLDER:-}${SSH_AUTH_SOCK:-}"
test ! -e "$HOME/.cosmosforge/config.toml"
test ! -e seed/rubrics/ladder.json
test -r seed/rubrics/terminal-bench-science.toml
harbor init --task terminal-bench-science/probe -o work
test -f work/probe/task.toml
gfortran --version >/dev/null
Rscript -e 'stopifnot(1+1 == 2)'
mkdir -p output/task/environment/data
cp seed/paper/paper.pdf output/task/environment/data/fixture.pdf
touch work/check
cd output/task
"""+ "".join(f"mkdir -p {Path(name).parent} && echo fixture > {name}\n" for name in REQUIRED) +
                         """echo '[environment]' > task.toml
echo '{"type":"result"}' >&3
""")
        agent.chmod(0o755)
        cf = self.root / "cf"
        cf.write_text("""#!/bin/sh
set -eu
echo "$*" >> "$CF_TEST_LOG"
case "$1" in
  submit) test -s "$2/task.toml" ;;
  review) echo RUN_ID=fixture ;;
  results) echo '{"state":"done","passed":true,"report":{"checks":[{"name":"rubrics","ladder_check":{"passed":true}}]}}' ;;
esac
""")
        cf.chmod(0o755)
        cf_log = self.root / "calls"
        runs = self.root / "runs"
        argv = ["machine", str(self.paper), "--cf-folder", "science", "--runs-dir", str(runs), "--settings", str(settings)]
        with patch.dict(os.environ, PATH=f"{self.root}:{os.environ['PATH']}", CF_TEST_LOG=str(cf_log)), \
                patch("sys.argv", argv):
            main()
        family, = runs.iterdir()
        archive = family / "r000"
        workspace = self.root / "workspace" / archive.parent.name / archive.name
        self.assertEqual(cf_log.read_text().splitlines(), [
            f"submit {workspace}/output/task --folder science --name paper",
            "review science/paper --check format,oracle-nop,ngrams,rubrics --detach --k8s",
            "results fixture --details --output json"])
        self.assertIn("RUN_ID=fixture", (archive / "cf-review.log").read_text())
        self.assertTrue((workspace / "work/check").exists())
        self.assertEqual(list(workspace.glob(".agent-tmp-*")), [])
        self.assertEqual([], list((archive / "initial-workspace/work").iterdir()))
        self.assertEqual([], list((archive / "initial-workspace/output/task").iterdir()))
        self.assertEqual(json.loads((archive / "trace.jsonl").read_text()), {"type": "result"})
        self.assertTrue((self.root / "reviews" / family.name / archive.name / "report.json").is_file())
        (workspace / "output/task/task.toml").unlink()
        with self.assertRaisesRegex(ValueError, "task.toml"):
            validate(workspace / "output/task", archive / "initial-workspace/seed/paper/paper.pdf")
