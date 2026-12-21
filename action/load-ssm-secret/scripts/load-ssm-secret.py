#!/usr/bin/env python3
"""Read one SSM SecureString, mask it in the job log, and export it through GITHUB_ENV.

The value is printed only as the data of ::add-mask:: commands, which the runner consumes, and
every one of them is flushed before anything is written to GITHUB_ENV. Errors never include what
`aws` printed or an exception's text, because either could hold the value.

Reads PARAMETER_NAME, ENV_NAME and PARAMETER_REGION (may be empty) from the environment.
"""
import json
import os
import re
import secrets
import shutil
import subprocess
import sys

# Names, paths, `name:version` selectors and ARNs.
PARAMETER_NAME = re.compile(r"[A-Za-z0-9/][A-Za-z0-9_./:-]*")
REGION = re.compile(r"[a-z]{2,}(?:-[a-z0-9]+)+")
VARIABLE_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")

# Variables that the runner owns, or that make a later step load code or run differently. They are
# compared in upper case, as the runner compares its own block list.
RESERVED_PREFIXES = ("GITHUB_", "RUNNER_", "ACTIONS_", "INPUT_", "LD_", "DYLD_", "BASH_", "GIT_CONFIG",
                     "NPM_CONFIG_")
RESERVED_NAMES = frozenset((
    "CI", "PATH", "HOME", "SHELL", "TMPDIR",
    "ENV", "IFS", "PS4", "SHELLOPTS", "BASHOPTS", "CDPATH", "GLOBIGNORE", "PROMPT_COMMAND",
    "NODE_OPTIONS", "NODE_PATH", "BUN_OPTIONS",
    "PYTHONPATH", "PYTHONHOME", "PYTHONSTARTUP", "PYTHONINSPECT",
    "PERL5LIB", "PERL5OPT", "RUBYLIB", "RUBYOPT",
    "JAVA_TOOL_OPTIONS", "JDK_JAVA_OPTIONS", "_JAVA_OPTIONS",
    "GIT_SSH", "GIT_SSH_COMMAND", "GIT_ASKPASS", "GIT_EXEC_PATH", "GIT_EXTERNAL_DIFF", "SSH_ASKPASS",
))

# The error code in "An error occurred (AccessDeniedException) when calling the GetParameter ...".
AWS_ERROR_CODE = re.compile(r"An error occurred \(([A-Za-z0-9.]{1,80})\) when calling the \w+ operation")
# Failures before AWS answers have no code. Recognised text is replaced by our own words.
AWS_CLIENT_ERRORS = (
    ("Unable to locate credentials", "no AWS credentials; configure them in an earlier step"),
    ("You must specify a region", "no AWS region; set aws-region or configure one in an earlier step"),
    ("Could not connect to the endpoint", "could not connect to AWS; check the region and the network"),
)


class LoadError(Exception):
    """A failure whose message is safe to print: it never holds aws output."""


def escape_data(text):
    """Escape workflow command data. The runner reverses exactly these three; % must come first."""
    return text.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")


def check_inputs(parameter, variable, region):
    # "://" would make the aws CLI read the name from a file or URL.
    if not PARAMETER_NAME.fullmatch(parameter) or "://" in parameter:
        raise LoadError(f"parameter-name is not an SSM parameter name or ARN: '{parameter}'")
    if not VARIABLE_NAME.fullmatch(variable):
        raise LoadError(f"env-name is not a valid environment variable name: '{variable}'")
    if variable.upper() in RESERVED_NAMES or variable.upper().startswith(RESERVED_PREFIXES):
        raise LoadError(f"env-name '{variable}' is reserved: it can change how the runner or later steps work")
    if region and not REGION.fullmatch(region):
        raise LoadError(f"aws-region is not an AWS region: '{region}'")


def describe_failure(status, stderr):
    """Say why aws failed without quoting its output."""
    text = stderr.decode("utf-8", "replace")
    match = AWS_ERROR_CODE.search(text)
    if match:
        return match.group(1)
    for marker, message in AWS_CLIENT_ERRORS:
        if marker in text:
            return message
    return f"aws exited with status {status}; its output is not shown because it could hold the value"


def fetch(parameter, region, environ):
    """Return the decrypted value of a SecureString parameter."""
    aws = shutil.which("aws", path=environ.get("PATH", ""))
    if not aws:
        raise LoadError("the aws CLI is not on PATH; install it in an earlier step")
    # JSON output keeps the value exact; text output would lose track of its trailing newlines.
    command = [aws, "ssm", "get-parameter", "--name", parameter, "--with-decryption", "--output", "json"]
    if region:
        command += ["--region", region]
    result = subprocess.run(
        command,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        # No pager, and UTF-8 output whatever the runner's locale is.
        env={**environ, "AWS_PAGER": "", "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"},
        check=False,
    )
    if result.returncode != 0:
        raise LoadError(f"cannot read '{parameter}': {describe_failure(result.returncode, result.stderr)}")
    try:
        found = json.loads(result.stdout.decode("utf-8"))["Parameter"]
        kind, value = found["Type"], found["Value"]
        value.encode("utf-8")  # a lone surrogate cannot be exported
    except (ValueError, KeyError, TypeError, AttributeError):
        # `from None`: the original exception can carry the document.
        raise LoadError(f"cannot read '{parameter}': aws returned an unexpected response") from None
    if kind != "SecureString":
        raise LoadError(f"'{parameter}' is not a SecureString; store secrets as SecureString parameters")
    if not value.strip():
        raise LoadError(f"'{parameter}' is empty or only whitespace")
    if "\0" in value:
        raise LoadError(f"'{parameter}' contains a NUL character, which an environment variable cannot hold")
    return value


def mask_commands(value):
    """The ::add-mask:: commands for the whole value and for each of its non-empty lines.

    Logs are masked line by line, so masking only the whole of a multi-line value hides nothing.
    Current runners also split the value themselves; masking each line here does not rely on that.
    Lines are masked as written and without surrounding whitespace, in case a tool trims them.
    """
    masks = [value]
    for line in re.split(r"[\r\n]+", value):
        masks += [line, line.strip()]
    # dict.fromkeys drops duplicates and keeps the order. The runner rejects blank masks.
    return [f"::add-mask::{escape_data(mask)}\n" for mask in dict.fromkeys(masks) if mask.strip()]


def env_entry(variable, value):
    """The GITHUB_ENV heredoc for the value, with a delimiter that is not in it.

    The runner takes everything up to the newline before the delimiter, so the value keeps its own
    trailing newlines.
    """
    delimiter = f"ghadelimiter_{secrets.token_hex(16)}"
    while delimiter in value:
        delimiter = f"ghadelimiter_{secrets.token_hex(16)}"
    return f"{variable}<<{delimiter}\n{value}\n{delimiter}\n"


def load(environ, stdout):
    parameter = environ.get("PARAMETER_NAME", "")
    variable = environ.get("ENV_NAME", "")
    region = environ.get("PARAMETER_REGION", "")
    if environ.get("RUNNER_OS") == "Windows":
        # There the runner also ends lines at CRLF, so a value that ends in CR would lose it.
        raise LoadError("Windows runners are not supported")
    env_file = environ.get("GITHUB_ENV")
    if not env_file:
        raise LoadError("GITHUB_ENV is not set; run this as a GitHub Actions step")
    check_inputs(parameter, variable, region)
    value = fetch(parameter, region, environ)

    # The masks must be out before the value is written anywhere: a failure to print them stops here.
    stdout.write("".join(mask_commands(value)).encode("utf-8"))
    stdout.flush()
    with open(env_file, "ab") as handle:
        handle.write(env_entry(variable, value).encode("utf-8"))
    stdout.write(f"Exported '{parameter}' as {variable} (masked).\n".encode("utf-8"))


def main(environ=None, stdout=None):
    environ = dict(os.environ) if environ is None else environ
    stdout = sys.stdout.buffer if stdout is None else stdout
    try:
        load(environ, stdout)
        stdout.flush()
        return 0
    except LoadError as error:
        message = str(error)
    except Exception as error:
        # No traceback and no exception text: either could hold the value.
        message = f"unexpected {type(error).__name__} while loading the parameter"
    stdout.write(f"::error title=Load SSM secret::{escape_data(message)}\n".encode("utf-8", "replace"))
    stdout.flush()
    return 1


if __name__ == "__main__":
    sys.exit(main())
