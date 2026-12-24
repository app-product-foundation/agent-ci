"""Tests for the tool restrictions in action/claude-review/action.yml.

Run from the repository root: python3 -m unittest discover -s tests
"""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ACTION = ROOT / "action/claude-review/action.yml"


def claude_args():
    """Return the folded `claude_args: >-` block of the claude-code-action step as one line."""
    lines = ACTION.read_text(encoding="utf-8").splitlines()
    start = next(i for i, line in enumerate(lines) if line.strip() == "claude_args: >-")
    indent = len(lines[start]) - len(lines[start].lstrip())
    block = []
    for line in lines[start + 1:]:
        if line.strip() and len(line) - len(line.lstrip()) <= indent:
            break
        block.append(line.strip())
    return " ".join(part for part in block if part)


def flag_values(args, flag):
    return re.findall(rf'{re.escape(flag)} "([^"]*)"', args)


class ToolRestrictionTest(unittest.TestCase):
    def denied(self):
        return [
            rule.strip()
            for value in flag_values(claude_args(), "--disallowedTools")
            for rule in value.split(",")
        ]

    def test_git_directory_is_denied(self):
        # claude-code-action writes github_token into .git/config; the review must not read it.
        self.assertIn("Read(./.git/**)", self.denied())

    def test_proc_is_denied(self):
        # Process environments under /proc hold the job's tokens.
        self.assertIn("Read(//proc/**)", self.denied())

    def test_write_tools_are_denied(self):
        for tool in ("Bash", "Edit", "Write", "NotebookEdit", "WebFetch", "WebSearch", "mcp__*"):
            self.assertIn(tool, self.denied())

    def test_permission_mode_is_default(self):
        # claude-code-action puts --permission-mode auto before our claude_args; in auto mode a
        # call that needs permission may run. Ours must be the only mode in claude_args.
        modes = re.findall(r"--permission-mode (\S+)", claude_args())
        self.assertEqual(modes, ["default"])

    def test_only_file_tools_exist(self):
        # A shell command, even `gh pr view`, can print the job's tokens or contact another host.
        self.assertEqual(flag_values(claude_args(), "--tools"), ["Read,Grep,Glob"])

    def test_nothing_is_allowed_by_name(self):
        # `--allowedTools Read` would let Read open files outside the checkout and --add-dir.
        self.assertNotRegex(claude_args(), r"--allowed-?[tT]ools")

    def test_mcp_servers_are_not_loaded(self):
        self.assertIn("--strict-mcp-config", claude_args().split())
        self.assertNotIn("--mcp-config", claude_args().split())

    def test_pull_request_is_prepared_before_claude(self):
        text = ACTION.read_text(encoding="utf-8")
        self.assertLess(text.index("scripts/prepare-pull-request.py"), text.index("id: claude\n"))
        self.assertIn("--add-dir ${{ steps.pull-request.outputs.dir }}", claude_args())

    def test_checkout_settings_are_not_loaded(self):
        self.assertIn("--setting-sources user", claude_args())

    def test_error_step_does_not_print_a_withheld_reply(self):
        text = ACTION.read_text(encoding="utf-8")
        step = text[text.index("- name: Show the Claude error"):]
        self.assertIn("if: failure() && steps.claude.outcome == 'failure'", step.split("\n")[1])

    def test_comment_is_posted_after_claude(self):
        text = ACTION.read_text(encoding="utf-8")
        self.assertLess(text.index("id: claude"), text.index("- name: Post the review comment"))
        self.assertIn("scripts/post-comment.py", text)


if __name__ == "__main__":
    unittest.main()
