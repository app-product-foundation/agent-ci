"""Tests for scripts/check-tool-versions.py, without the network.

Run from the repository root: python3 -m unittest discover -s tests
"""
import base64
import contextlib
import datetime
import importlib.util
import io
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("check_tool_versions", ROOT / "scripts/check-tool-versions.py")
tools = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tools)

NOW = datetime.datetime(2026, 12, 24, tzinfo=datetime.timezone.utc)
OLD, NEW = "2026-12-01T00:00:00Z", "2026-12-23T00:00:00Z"


def release(tag, published=OLD, **flags):
    return {"tag_name": tag, "published_at": published, "draft": False, "prerelease": False, **flags}


class CheckToolVersionsTest(unittest.TestCase):
    def run_check(self, extra=None, bun=None):
        """Every tool is current, except for the extra releases and another Bun."""
        def fetch(path):
            if "claude-code-action" in path:
                version = bun or tools.pinned(tools.REVIEW_TOOLS, "BUN_VERSION")
                return {"content": base64.b64encode(f"    bun-version: {version}\n".encode()).decode()}
            repository = path.removeprefix("repos/").split("/releases")[0]
            return [release("v" + tools.pinned(*tools.TOOLS[repository]))] + (extra or {}).get(repository, [])
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            result = tools.check(NOW, fetch)
        return result, output.getvalue()

    def test_current(self):
        result, output = self.run_check()
        self.assertTrue(result)
        self.assertNotIn("::", output)

    def test_behind_fails(self):
        result, output = self.run_check({"cli/cli": [release("v999.10.0"), release("v999.9.0")]})
        self.assertFalse(result)
        self.assertIn("is behind 999.10.0", output)

    def test_new_and_unstable_releases_do_not_count(self):
        result, _ = self.run_check({"cli/cli": [
            release("v999.0.0", NEW), release("v999.0.0", prerelease=True), release("v999.0.0-rc.1")]})
        self.assertTrue(result)

    def test_held_tool_only_warns(self):
        result, output = self.run_check({"Sparticuz/chromium": [release("v999.0.0")]})
        self.assertTrue(result)
        self.assertIn("::warning", output)

    def test_bun_must_match_the_review_action(self):
        result, output = self.run_check(bun="0.0.1")
        self.assertFalse(result)
        self.assertIn("is not 0.0.1", output)

    def test_no_release_is_an_error(self):
        with self.assertRaises(tools.CheckError):
            tools.latest("cli/cli", NOW, lambda path: [])


if __name__ == "__main__":
    unittest.main()
