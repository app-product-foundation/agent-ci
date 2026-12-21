"""Tests for action/load-ssm-secret, with a stubbed `aws` and no credentials.

Run from the repository root: python3 -m unittest discover -s tests
"""
import importlib.util
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
ACTION_DIR = ROOT / "action/load-ssm-secret"
ACTION = ACTION_DIR / "action.yml"
SCRIPT = ACTION_DIR / "scripts/load-ssm-secret.py"
PARAMETER = "/example/app/token"
MASK = "::add-mask::"

# Records its arguments, one per line, then replays the canned streams and exit status.
AWS_STUB = """#!/bin/sh
printf '%s\\n' "$@" > "$STUB_DIR/args"
cat "$STUB_DIR/stderr" >&2
cat "$STUB_DIR/stdout"
exit "$(cat "$STUB_DIR/status")"
"""

spec = importlib.util.spec_from_file_location("load_ssm_secret", SCRIPT)
load_ssm_secret = importlib.util.module_from_spec(spec)
spec.loader.exec_module(load_ssm_secret)


def response(value, kind="SecureString"):
    return json.dumps({"Parameter": {"Name": PARAMETER, "Type": kind, "Value": value, "Version": 1}})


def unescape(data):
    """actions/runner ActionCommand.UnescapeData: the same replacements in the same order."""
    return data.replace("%0D", "\r").replace("%0A", "\n").replace("%25", "%")


def read_env_file(text):
    """actions/runner EnvFileKeyValuePairs on Linux, for heredoc entries: only LF ends a line."""
    pairs, index = {}, 0
    while index < len(text):
        end = text.index("\n", index)
        name, delimiter = text[index:end].split("<<", 1)
        start = index = end + 1
        value_end = start
        while True:
            end = text.index("\n", index)  # raises when the delimiter is missing
            line, index = text[index:end], end + 1
            if line == delimiter:
                break
            value_end = end
        pairs[name] = text[start:value_end]
    return pairs


class StubbedAwsTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.dir = Path(temp.name)
        self.bin = self.dir / "bin"
        self.bin.mkdir()
        stub = self.bin / "aws"
        stub.write_text(AWS_STUB, encoding="utf-8")
        stub.chmod(0o755)
        self.env_file = self.dir / "github_env"
        self.env_file.touch()

    def environ(self, **overrides):
        environ = {
            "PATH": f"{self.bin}{os.pathsep}{os.environ['PATH']}",
            "STUB_DIR": str(self.dir),
            "GITHUB_ENV": str(self.env_file),
            "PARAMETER_NAME": PARAMETER,
            "ENV_NAME": "APP_TOKEN",
            "PARAMETER_REGION": "",
        }
        environ.update(overrides)
        return environ

    def stub_aws(self, stdout="", stderr="", status=0):
        (self.dir / "stdout").write_bytes(stdout.encode("utf-8"))
        (self.dir / "stderr").write_bytes(stderr.encode("utf-8"))
        (self.dir / "status").write_text(str(status), encoding="utf-8")

    def run_script(self, command=None, **overrides):
        """Run the script as a process; return (exit status, stdout + stderr)."""
        result = subprocess.run(
            command or [sys.executable, "-I", str(SCRIPT)],
            env=self.environ(**overrides), capture_output=True, check=False,
        )
        return result.returncode, result.stdout.decode("utf-8") + result.stderr.decode("utf-8")

    def exported(self):
        return read_env_file(self.env_file.read_bytes().decode("utf-8"))

    def aws_args(self):
        return (self.dir / "args").read_text(encoding="utf-8").split("\n")[:-1]

    def assert_not_leaked(self, value, output):
        """The value, its lines and its escaped form appear only in mask commands."""
        visible = "\n".join(line for line in output.split("\n") if not line.startswith(MASK))
        for secret in [value, load_ssm_secret.escape_data(value), *re.split(r"[\r\n]+", value)]:
            if secret.strip():
                self.assertNotIn(secret, visible)

    def assert_loaded(self, value):
        self.stub_aws(response(value))
        status, output = self.run_script()
        self.assertEqual(status, 0, output)
        self.assertEqual(self.exported(), {"APP_TOKEN": value})
        self.assert_not_leaked(value, output)
        masks = [unescape(line[len(MASK):]) for line in output.split("\n") if line.startswith(MASK)]
        self.assertEqual(masks[0], value)
        for line in re.split(r"[\r\n]+", value):
            if line.strip():
                self.assertIn(line, masks)
                self.assertIn(line.strip(), masks)
        self.assertTrue(all(mask.strip() for mask in masks), masks)
        return output

    def assert_rejected(self, message, value=None, **overrides):
        status, output = self.run_script(**overrides)
        self.assertEqual(status, 1, output)
        self.assertRegex(output, r"\A::error title=Load SSM secret::[^\n]*\n\Z")
        self.assertIn(message, output)
        self.assertNotIn("Traceback", output)
        self.assertEqual(self.env_file.read_bytes(), b"")
        if value is not None:
            self.assertNotIn(value, output)
        return output


class LoadTest(StubbedAwsTest):
    def test_plain_value(self):
        output = self.assert_loaded("s3cret-value")
        self.assertEqual(output, f"{MASK}s3cret-value\nExported '{PARAMETER}' as APP_TOKEN (masked).\n")
        self.assertEqual(
            self.aws_args(),
            ["ssm", "get-parameter", "--name", PARAMETER, "--with-decryption", "--output", "json"],
        )

    def test_region(self):
        self.stub_aws(response("s3cret-value"))
        status, output = self.run_script(PARAMETER_REGION="eu-west-1")
        self.assertEqual(status, 0, output)
        self.assertEqual(self.aws_args()[-2:], ["--region", "eu-west-1"])

    def test_values_are_preserved_and_masked(self):
        for name, value in {
            "percent": "p%ssw0rd%",
            "percent that looks escaped": "abc%0Adef%25ghi%0D",
            "multi-line": "-----BEGIN KEY-----\nAAAAexample\n\nBBBBexample\n-----END KEY-----",
            "crlf": "first-line\r\nsecond-line\r\n",
            "lone cr": "first-line\rsecond-line",
            "one trailing newline": "one-line-value\n",
            "blank lines around": "\n\nmiddle-value\n\n\n",
            "indented lines": "  indented-line\n\ttabbed-line  ",
            "looks like commands": "::stop-commands::tok\n##[error]boom\n::add-mask::nested",
            "looks like a heredoc": "APP_TOKEN<<EOF\ninner-value\nEOF",
            "non-ascii": "pässwörd-鍵-🔑",
        }.items():
            with self.subTest(name):
                self.env_file.write_bytes(b"")
                self.assert_loaded(value)

    def test_utf8_output_in_the_c_locale(self):
        value = "pässwörd-鍵"
        self.stub_aws(json.dumps({"Parameter": {"Type": "SecureString", "Value": value}}, ensure_ascii=False))
        status, output = self.run_script(LC_ALL="C")
        self.assertEqual(status, 0, output)
        self.assertEqual(self.exported(), {"APP_TOKEN": value})

    def test_existing_env_file_content_is_kept(self):
        self.env_file.write_bytes(b"OTHER<<X\nkept\nX\n")
        self.stub_aws(response("s3cret-value"))
        self.run_script()
        self.assertEqual(self.exported(), {"OTHER": "kept", "APP_TOKEN": "s3cret-value"})

    def test_xtrace_does_not_show_the_value(self):
        # The step's own command, traced as `set -x` or a debug shell would.
        run = re.search(r"^      run: (.+)$", ACTION.read_text(encoding="utf-8"), re.M).group(1)
        value = "first-line%\nsecond-line"
        self.stub_aws(response(value))
        status, output = self.run_script(
            command=["bash", "-xc", run], GITHUB_ACTION_PATH=str(ACTION_DIR)
        )
        self.assertEqual(status, 0, output)
        self.assertIn("+ python3 -I", output)
        self.assertEqual(self.exported(), {"APP_TOKEN": value})
        self.assert_not_leaked(value, output)


class FailureTest(StubbedAwsTest):
    def test_blank_values(self):
        for value in ("", " ", "\n", " \t\r\n "):
            with self.subTest(repr(value)):
                self.stub_aws(response(value))
                self.assert_rejected("is empty or only whitespace")

    def test_nul(self):
        self.stub_aws(response("abc\0def"))
        self.assert_rejected("NUL", value="abc")

    def test_missing_parameter(self):
        self.stub_aws(
            stderr="\nAn error occurred (ParameterNotFound) when calling the GetParameter operation: \n",
            status=254,
        )
        self.assert_rejected(f"cannot read '{PARAMETER}': ParameterNotFound")

    def test_client_errors(self):
        for stderr, message in (
            ("Unable to locate credentials. You can configure credentials ...", "no AWS credentials"),
            ("You must specify a region. You can also ...", "no AWS region"),
        ):
            with self.subTest(message):
                self.stub_aws(stderr=stderr, status=253)
                self.assert_rejected(message)

    def test_aws_failure_output_is_not_shown(self):
        value = "s3cret-value"
        self.stub_aws(stdout=response(value), stderr=f"boom {value}\n::warning::{value}", status=255)
        self.assert_rejected("aws exited with status 255", value=value)

    def test_unexpected_responses(self):
        value = "s3cret-value"
        for name, stdout in {
            "nothing": "",
            "truncated": response(value)[:-3],
            "not json": value,
            "a list": json.dumps([value]),
            "a string": json.dumps(value),
            "null parameter": json.dumps({"Parameter": None}),
            "no type": json.dumps({"Parameter": {"Value": value}}),
            "no value": json.dumps({"Parameter": {"Type": "SecureString"}}),
            "value is not a string": json.dumps({"Parameter": {"Type": "SecureString", "Value": [value]}}),
            "lone surrogate": '{"Parameter": {"Type": "SecureString", "Value": "%s\\ud800"}}' % value,
        }.items():
            with self.subTest(name):
                self.stub_aws(stdout)
                self.assert_rejected("aws returned an unexpected response", value=value)

    def test_not_a_secure_string(self):
        for kind in ("String", "StringList"):
            with self.subTest(kind):
                self.stub_aws(response("plain-value", kind))
                self.assert_rejected("is not a SecureString", value="plain-value")

    def test_aws_is_not_installed(self):
        self.assert_rejected("aws CLI is not on PATH", PATH=str(self.dir / "nowhere"))

    def test_no_env_file(self):
        self.assert_rejected("GITHUB_ENV is not set", GITHUB_ENV="")

    def test_windows(self):
        self.assert_rejected("Windows runners are not supported", RUNNER_OS="Windows")

    def test_bad_inputs_never_reach_aws(self):
        for message, name, bad_values in (
            ("not a valid environment variable name", "ENV_NAME",
             ("", "1TOKEN", "APP-TOKEN", "APP TOKEN", "A=B", "A<<B", "APP_TOKEN\n", "TÖKEN")),
            ("is reserved", "ENV_NAME",
             ("GITHUB_TOKEN", "github_env", "RUNNER_TEMP", "ACTIONS_STEP_DEBUG", "INPUT_NAME", "PATH", "Path",
              "NODE_OPTIONS", "LD_PRELOAD", "DYLD_INSERT_LIBRARIES", "BASH_ENV", "ENV", "PYTHONPATH",
              "GIT_SSH_COMMAND", "GIT_CONFIG_COUNT", "npm_config_script_shell")),
            ("not an SSM parameter name", "PARAMETER_NAME",
             ("", "--debug", "file:///example", "https://example.com", "/a b", "/a\n")),
            ("not an AWS region", "PARAMETER_REGION", ("--debug", "nowhere", "eu-west-1\n")),
        ):
            for bad in bad_values:
                with self.subTest(name=name, value=bad):
                    self.assert_rejected(message, **{name: bad})
                    self.assertFalse((self.dir / "args").exists())

    def test_errors_cannot_inject_commands(self):
        output = self.assert_rejected("not a valid", ENV_NAME="A%0A\r\n::warning::injected")
        self.assertIn("A%250A%0D%0A::warning::injected", output)

    def test_parameter_name_forms(self):
        for good in ("token", "/example/app/token:3", "arn:aws:ssm:eu-west-1:000000000000:parameter/example/token"):
            load_ssm_secret.check_inputs(good, "APP_TOKEN", "us-gov-west-1")

    def test_unwritable_env_file(self):
        value = "s3cret-value"
        self.stub_aws(response(value))
        status, output = self.run_script(GITHUB_ENV=str(self.dir))
        self.assertEqual(status, 1)
        self.assertIn("::error title=Load SSM secret::unexpected IsADirectoryError", output)
        self.assertNotIn("Traceback", output)
        self.assert_not_leaked(value, output)

    def test_unexpected_exception_text_is_not_shown(self):
        out = io.BytesIO()
        with mock.patch.object(load_ssm_secret, "fetch", side_effect=RuntimeError("s3cret-value")):
            self.assertEqual(load_ssm_secret.main(self.environ(), out), 1)
        self.assertEqual(
            out.getvalue(),
            b"::error title=Load SSM secret::unexpected RuntimeError while loading the parameter\n",
        )


class OrderTest(StubbedAwsTest):
    VALUE = "first-line\nsecond-line"

    def test_masks_are_flushed_before_the_env_write(self):
        env_file, events = self.env_file, []

        class Recorder(io.BytesIO):
            def write(self, data):
                events.append(("write", bytes(data), env_file.stat().st_size))
                return super().write(data)

            def flush(self):
                events.append(("flush", b"", env_file.stat().st_size))

        self.stub_aws(response(self.VALUE))
        self.assertEqual(load_ssm_secret.main(self.environ(), Recorder()), 0)
        masks = [i for i, (_, data, _) in enumerate(events) if MASK.encode() in data]
        self.assertTrue(masks)
        # Everything up to and including the flush after the last mask saw an empty GITHUB_ENV.
        self.assertEqual(events[masks[-1] + 1][0], "flush")
        self.assertEqual({size for _, _, size in events[:masks[-1] + 2]}, {0})
        self.assertEqual(self.exported(), {"APP_TOKEN": self.VALUE})

    def test_nothing_is_exported_when_the_masks_cannot_be_printed(self):
        class Broken(io.BytesIO):
            def flush(self):
                raise BrokenPipeError

        self.stub_aws(response(self.VALUE))
        with self.assertRaises(BrokenPipeError):
            load_ssm_secret.main(self.environ(), Broken())
        self.assertEqual(self.env_file.read_bytes(), b"")


class DelimiterTest(unittest.TestCase):
    def test_delimiter_in_the_value_is_not_used(self):
        value = "before\nghadelimiter_aaaa\nafter"
        with mock.patch.object(load_ssm_secret.secrets, "token_hex", side_effect=["aaaa", "bbbb"]):
            entry = load_ssm_secret.env_entry("APP_TOKEN", value)
        self.assertTrue(entry.startswith("APP_TOKEN<<ghadelimiter_bbbb\n"))
        self.assertEqual(read_env_file(entry), {"APP_TOKEN": value})

    def test_delimiter_is_random(self):
        self.assertNotEqual(load_ssm_secret.env_entry("A", "x"), load_ssm_secret.env_entry("A", "x"))


class ActionWiringTest(unittest.TestCase):
    """action.yml passes each input through env, and never expands one inside `run:`."""

    def setUp(self):
        self.text = ACTION.read_text(encoding="utf-8")
        self.runs = self.text[self.text.index("\nruns:\n"):]

    def test_inputs(self):
        inputs = self.text[self.text.index("\ninputs:\n"):self.text.index("\nruns:\n")]
        required = dict(re.findall(r"^  ([a-z-]+):\n    description: .+\n    required: (true|false)$", inputs, re.M))
        self.assertEqual(required, {"parameter-name": "true", "env-name": "true", "aws-region": "false"})

    def test_env_matches_the_script(self):
        wired = dict(re.findall(r"^        ([A-Z_]+): \$\{\{ inputs\.([a-z-]+) \}\}$", self.runs, re.M))
        self.assertEqual(
            wired, {"PARAMETER_NAME": "parameter-name", "ENV_NAME": "env-name", "PARAMETER_REGION": "aws-region"}
        )
        source = SCRIPT.read_text(encoding="utf-8")
        for name in wired:
            self.assertIn(f'environ.get("{name}"', source)

    def test_run(self):
        self.assertEqual(
            re.findall(r"^ +run: (.*)$", self.runs, re.M),
            ['python3 -I "$GITHUB_ACTION_PATH/scripts/load-ssm-secret.py"'],
        )
        self.assertIn("using: composite", self.runs)
        self.assertIn("shell: bash", self.runs)


if __name__ == "__main__":
    unittest.main()
