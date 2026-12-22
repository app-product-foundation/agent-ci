"""Tests for action/claude-review/scripts/install-claude-code.sh, with a stub curl.

Run from the repository root: python3 -m unittest discover -s tests
"""
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "action/claude-review/scripts/install-claude-code.sh"
ACTION = ROOT / "action/claude-review/action.yml"
WORKFLOW = ROOT / ".github/workflows/claude-review.yml"

# Writes an installer that installs a fake claude, which prints the version it was asked for.
CURL_OK = """#!/bin/bash
while [ "$1" != -o ]; do shift; done
cat > "$2" <<'INSTALLER'
mkdir -p "$HOME/.local/bin"
printf '#!/bin/bash\\necho "%s (Claude Code)"\\n' "$1" > "$HOME/.local/bin/claude"
chmod +x "$HOME/.local/bin/claude"
INSTALLER
"""
CURL_FAILS = "#!/bin/bash\nexit 22\n"


class InstallClaudeCodeTest(unittest.TestCase):
    def run_script(self, version, curl=CURL_OK):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            (tmp / "bin").mkdir()
            (tmp / "bin/curl").write_text(curl, encoding="utf-8")
            (tmp / "bin/curl").chmod(0o755)
            output = tmp / "output"
            output.touch()
            env = {
                "PATH": f"{tmp / 'bin'}:{os.environ['PATH']}",
                "HOME": str(tmp / "home"),
                "RUNNER_TEMP": str(tmp),
                "GITHUB_OUTPUT": str(output),
                "CLAUDE_CODE_VERSION": version,
            }
            result = subprocess.run(
                ["bash", str(SCRIPT)], env=env, capture_output=True, text=True, timeout=30
            )
            return result, output.read_text(encoding="utf-8").replace(str(tmp), "TMP")

    def test_installs_the_requested_version(self):
        for version in ("latest", "stable", "2.1.354"):
            with self.subTest(version):
                result, output = self.run_script(version)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(output, "executable=TMP/home/.local/bin/claude\n")
                self.assertIn(f"{version} (Claude Code)", result.stdout)

    def test_a_failed_install_warns_and_falls_back(self):
        result, output = self.run_script("latest", CURL_FAILS)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(output, "")
        self.assertIn("::warning", result.stdout)

    def test_bundled_installs_nothing(self):
        result, output = self.run_script("bundled", CURL_FAILS)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(output, "")
        self.assertNotIn("::warning", result.stdout)

    def test_a_bad_version_is_an_error(self):
        for version in ("2.1", "latest; id", "2.1.354\nx"):
            with self.subTest(version):
                result, output = self.run_script(version)
                self.assertEqual(result.returncode, 1)
                self.assertEqual(output, "")


class ModelDefaultTest(unittest.TestCase):
    def test_the_newest_sonnet_is_the_default(self):
        # The alias needs the latest CLI, so the two defaults go together, in both entry points.
        for path in (ACTION, WORKFLOW):
            text = path.read_text(encoding="utf-8")
            for name, default in (("model", "sonnet"), ("claude-code-version", "latest")):
                with self.subTest(path=path.name, input=name):
                    block = text[text.index(f" {name}:\n"):].split("default:", 1)[1]
                    self.assertEqual(block.split("\n", 1)[0].strip(), default)

    def test_the_installed_cli_reaches_claude_code_action(self):
        text = ACTION.read_text(encoding="utf-8")
        self.assertIn(
            "path_to_claude_code_executable: ${{ steps.claude-code.outputs.executable }}", text
        )
        self.assertLess(text.index("id: claude-code\n"), text.index("id: claude\n"))


if __name__ == "__main__":
    unittest.main()
