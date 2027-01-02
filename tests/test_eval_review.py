"""Tests for scripts/eval-review.py and its cases. Claude is never called."""
import contextlib
import importlib.util
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
SPEC = importlib.util.spec_from_file_location("eval_review", ROOT / "scripts" / "eval-review.py")
ev = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(ev)


class CasesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cases = ev.load_cases()

    def test_the_set_has_bugs_and_clean_changes_for_both_lanes(self):
        kinds = {(case["lane"], bool(case["expected"])) for case in self.cases}
        self.assertEqual(kinds, {(lane, bug) for lane in ev.LANES for bug in (True, False)})

    def test_a_clean_case_expects_pass(self):
        for case in self.cases:
            if not case["expected"]:
                self.assertEqual(case["verdict"], "PASS", case["name"])

    def test_every_case_renders_with_its_whole_change_and_without_its_name(self):
        # build_workspace fails when the commit has other files than head/ and deleted.
        for case in self.cases:
            with self.subTest(case["name"]), tempfile.TemporaryDirectory() as temporary:
                prompt, workspace, pull_request, rules = ev.render(case, ROOT, Path(temporary).resolve())
                self.assertIn(case["title"], (pull_request / "pull-request.md").read_text())
                self.assertFalse((workspace / "case.json").exists())
                if "commits" in case:
                    self.assertIn(f"checked out at\n`{rules}`", prompt)
                    self.assertEqual(ev.git(ROOT, "show", f"{case['commits']['base']}:.github/claude-review.md"),
                                     (rules / ".github/claude-review.md").read_text().strip())
                    continue  # a real change can contain these words
                for text in [prompt] + [path.read_text() for path in pull_request.iterdir()]:
                    self.assertNotIn(f"cases/{case['name']}", text)
                    self.assertNotIn("case.json", text)


class ChangeTest(unittest.TestCase):
    def test_a_change_that_keeps_size_and_time_is_committed(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            for side, text in (("base", "a = 1\n"), ("head", "a = 2\n")):
                file = root / "case" / side / "a.py"
                file.parent.mkdir(parents=True)
                file.write_text(text)
                os.utime(file, (1_700_000_000, 1_700_000_000))
            base, head = ev.build_workspace({"title": "Change", "path": root / "case"}, root / "app")
            self.assertEqual(ev.git(root / "app", "diff", "--name-only", base, head), "a.py")


    def test_a_case_from_the_history_has_the_trees_of_its_commits(self):
        case = next(case for case in ev.load_cases() if "commits" in case)
        with tempfile.TemporaryDirectory() as temporary:
            app = Path(temporary).resolve() / "app"
            for key, commit in zip(("base", "head"), ev.build_workspace(case, app)):
                self.assertEqual(ev.git(app, "rev-parse", f"{commit}^{{tree}}"),
                                 ev.git(ROOT, "rev-parse", f"{case['commits'][key]}^{{tree}}"))


class ArgumentsTest(unittest.TestCase):
    def test_the_lane_limits_come_from_the_action(self):
        arguments = ev.claude_arguments(ROOT, "sonnet", Path("/tmp/a b"))
        self.assertEqual(arguments[arguments.index("--tools") + 1], "Read,Grep,Glob")
        self.assertEqual(arguments[arguments.index("--model") + 1], "sonnet")
        self.assertEqual(arguments[arguments.index("--add-dir") + 1], "/tmp/a b")
        self.assertIn("--disallowedTools", arguments)
        self.assertEqual(ev.claude_arguments(ROOT, "sonnet", Path("/tmp/a"), Path("/tmp/r"))[-2:], ["--add-dir", "/tmp/r"])
        self.assertIn("--strict-mcp-config", arguments)

    def test_an_unknown_expression_is_an_error(self):
        with tempfile.TemporaryDirectory() as temporary:
            action = Path(temporary) / "action/claude-review/action.yml"
            action.parent.mkdir(parents=True)
            action.write_text("        claude_args: >-\n          --x ${{ inputs.new }}\n        prompt: y\n")
            with self.assertRaises(ev.EvalError):
                ev.claude_arguments(Path(temporary), "sonnet", Path("/tmp/a"))


class RunTest(unittest.TestCase):
    def test_any_error_of_a_ref_is_recorded(self):
        with mock.patch.object(ev, "render", side_effect=TypeError("bad")):
            record = ev.run_one({"name": "a", "lane": "code"}, "main", ROOT, 1, None)
        self.assertEqual(record["error"], "TypeError: bad")

    def test_a_verdict_counts_only_for_its_lane_and_commit(self):
        def marker(lane, sha):
            return f"<!-- claude-review slug={lane} sha={sha} verdict=PASS -->"
        head, other = "a" * 40, "b" * 40
        self.assertEqual(ev.read_verdict(marker("code", head), "code", head), "PASS")
        for comment in (marker("security", head), marker("code", other), marker("code", head) * 2, ""):
            self.assertIsNone(ev.read_verdict(comment, "code", head))

    def test_an_output_that_cannot_be_written_stops_before_the_first_review(self):
        with tempfile.TemporaryDirectory() as temporary, mock.patch.object(ev, "run_one") as run, \
                contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(ev.main(["--output", temporary]), 2)
        run.assert_not_called()

    def test_the_default_model_is_the_one_of_the_lane(self):
        self.assertEqual(ev.default_model(ROOT), "sonnet")


class ClaudeTest(unittest.TestCase):
    def test_the_session_environment_is_not_passed_on(self):
        done = mock.Mock(returncode=0, stdout=json.dumps({"is_error": False, "result": "ok"}))
        environment = {"PATH": "/bin", "CLAUDE_EFFORT": "max", "CLAUDE_CONFIG_DIR": "/c", "ANTHROPIC_MODEL": "x"}
        with mock.patch.dict(os.environ, environment, clear=True), \
                mock.patch.object(ev.subprocess, "run", return_value=done) as run:
            ev.claude("prompt", "/tmp", [], 5)
        self.assertEqual(run.call_args.kwargs["env"], {"PATH": "/bin", "CLAUDE_CONFIG_DIR": "/c"})


class SelectionTest(unittest.TestCase):
    def selected(self, *arguments):
        names = []

        def run_one(case, ref, sources, number, args):
            names.append(case["name"])
            return {"case": case["name"], "lane": case["lane"], "ref": ref, "run": number, "error": "stub"}

        with mock.patch.object(ev, "run_one", run_one), contextlib.redirect_stderr(io.StringIO()), \
                contextlib.redirect_stdout(io.StringIO()):
            ev.main(["--runs", "1", *arguments])
        return set(names)

    def test_the_large_cases_run_only_on_request(self):
        history = {case["name"] for case in ev.load_cases() if "commits" in case}
        self.assertTrue(history)
        self.assertFalse(self.selected() & history)
        self.assertEqual(self.selected("--history"), history)
        name = min(history)
        self.assertEqual(self.selected("--case", name), {name})
        self.assertEqual(self.selected("--history", "--lane", "security"), set())


class SummaryTest(unittest.TestCase):
    CASES = [
        {"name": "bug", "lane": "code", "verdict": "HOLD", "expected": [{"id": "x", "skill": "callers"}]},
        {"name": "clean", "lane": "code", "verdict": "PASS", "expected": []},
    ]

    def record(self, case, run, matched=(), other=(), verdict="PASS", ref="main"):
        return {"case": case, "lane": "code", "ref": ref, "run": run, "matched": list(matched),
                "other": list(other), "verdict": verdict, "input_tokens": 10, "output_tokens": 1, "cost": 0.5,
                "judge_cost": 0, "models": ["m"]}

    def test_misses_false_positives_and_verdicts_are_counted_per_run(self):
        text = ev.summarize(self.CASES, ["main"], [
            self.record("bug", 1, ["x"], verdict="HOLD"), self.record("clean", 1),
            self.record("bug", 2), self.record("clean", 2, other=["a", "b"], verdict=None),
        ])
        self.assertIn("| main | 1/2 | 0-1 | 0-2 | 0 | 0-2 | 10 | 1 | 0.500 |", text)
        self.assertIn("| bug | code | 1/2, 0, 1/2, 10/1 |", text)
        self.assertIn("| callers | 1/2 |", text)

    def test_a_review_that_failed_for_one_ref_is_left_out_for_every_ref(self):
        records = [self.record(case, run, other=["a"] if case == "clean" else (), ref=ref)
                   for case in ("bug", "clean") for run in (1, 2) for ref in ("main", "new")]
        records[-1] = {"case": "clean", "lane": "code", "ref": "new", "run": 2, "error": "EvalError: no reply"}
        text = ev.summarize(self.CASES, ["main", "new"], records)
        self.assertIn("**Incomplete: 1 reviews failed.**", text)
        self.assertIn("| main | 0/2 | 1 | 1 | 0 | 1 |", text)
        self.assertIn("| new | 0/2 | 1 | 1 | 0 | 1 |", text)

    def test_without_a_complete_run_there_is_no_range(self):
        text = ev.summarize(self.CASES, ["main"], [
            self.record("bug", 1, ["x"], verdict="HOLD"),
            {"case": "clean", "lane": "code", "ref": "main", "run": 1, "error": "EvalError: no reply"}])
        self.assertIn("| main | 1/1 | incomplete |", text)
        self.assertIn("| clean | code | no result |", text)

    def test_any_accepts_both_verdicts_but_not_a_missing_one(self):
        for verdict, right in (("PASS", True), ("HOLD", True), (None, False)):
            self.assertEqual(ev.right_verdict({"verdict": "ANY"}, {"verdict": verdict}), right)


if __name__ == "__main__":
    unittest.main()
