#!/usr/bin/env python3
"""Run COMMANDS, one per line, each in its own bash. See ../action.yml."""
import os
import subprocess
import sys
import time


def escape(text):
    return text.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")


def main():
    env = dict(os.environ)
    # Not passed on: a product's scripts should not see this action's own variables.
    commands = env.pop("COMMANDS")
    directory = env.pop("COMMANDS_DIRECTORY")
    title = env.pop("COMMANDS_TITLE")
    keep_going = env.pop("COMMANDS_KEEP_GOING") == "true"
    env.pop("SCRIPT", None)
    lines = [line.strip() for line in commands.splitlines()]
    lines = [line for line in lines if line and not line.startswith("#")]

    if not lines:
        print(f"::error title={title}::There is no command to run.")
        return 1
    for line in lines:
        if line.endswith("\\"):
            print(f"::error title={title}::Each line is one command; a line cannot continue: {escape(line)}")
            return 1

    rows, failed = [], False
    for line in lines:
        if failed and not keep_going:
            rows.append((line, "not run", ""))
            continue
        print(f"::group::{escape(line)}", flush=True)
        start = time.monotonic()
        code = subprocess.run(["bash", "-euo", "pipefail", "-c", line], cwd=directory, env=env).returncode
        seconds = round(time.monotonic() - start)
        print("::endgroup::", flush=True)
        if code:
            failed = True
            print(f"::error title={title}::Exit code {code}: {escape(line)}", flush=True)
        else:
            print(f"Passed in {seconds} s: {line}", flush=True)
        rows.append((line, f"failed ({code})" if code else "passed", f"{seconds} s"))

    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as file:
            file.write(f"### {title}\n\n| Command | Result | Time |\n|---|---|---|\n")
            for line, result, seconds in rows:
                code = line.replace("&", "&amp;").replace("<", "&lt;").replace("|", "&#124;")
                file.write(f"| <code>{code}</code> | {result} | {seconds} |\n")
            file.write("\n")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
