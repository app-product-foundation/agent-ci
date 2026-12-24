"""Tests for action/run-commands/scripts/run-commands.py.

Run from the repository root: python3 -m unittest discover -s tests
"""
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "action/run-commands/scripts/run-commands.py"


class RunCommandsTest(unittest.TestCase):
    def run_script(self, commands, keep_going="false"):
        with tempfile.TemporaryDirectory() as tmp:
            summary = Path(tmp) / "summary"
            (Path(tmp) / "dir").mkdir()
            result = subprocess.run(
                [sys.executable, "-I", str(SCRIPT)], capture_output=True, text=True, cwd=tmp,
                env={"PATH": os.environ["PATH"], "COMMANDS": commands, "COMMANDS_DIRECTORY": "dir",
                     "COMMANDS_TITLE": "Checks", "COMMANDS_KEEP_GOING": keep_going, "SCRIPT": "x",
                     "GITHUB_STEP_SUMMARY": str(summary)})
            self.summary = summary.read_text(encoding="utf-8") if summary.exists() else ""
            return result

    def test_each_line_runs_in_the_directory(self):
        result = self.run_script("# note\n\nbasename \"$PWD\"\nA=1 && echo a$A | tr a b\n")
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn("\ndir\n", result.stdout)
        self.assertIn("\nb1\n", result.stdout)
        self.assertIn("&#124; tr a b</code> | passed", self.summary)

    def test_stops_at_the_first_failure(self):
        result = self.run_script("exit 3\necho later")
        self.assertEqual(result.returncode, 1)
        self.assertIn("::error title=Checks::Exit code 3: exit 3", result.stdout)
        self.assertNotIn("\nlater\n", result.stdout)
        self.assertIn("<code>echo later</code> | not run", self.summary)

    def test_keep_going_still_fails(self):
        result = self.run_script("false\necho later", keep_going="true")
        self.assertEqual(result.returncode, 1)
        self.assertIn("\nlater\n", result.stdout)

    def test_a_failure_inside_a_line_counts(self):
        for line in ("false; true", "false | cat", "echo $UNSET"):
            with self.subTest(line):
                self.assertEqual(self.run_script(line).returncode, 1)

    def test_no_command_and_continued_lines_fail(self):
        for commands in ("", "# only a comment", "echo a \\\n  b"):
            with self.subTest(commands):
                self.assertEqual(self.run_script(commands).returncode, 1)

    def test_own_variables_are_not_passed_on(self):
        self.assertNotIn("COMMANDS", self.run_script("env").stdout)


if __name__ == "__main__":
    unittest.main()
