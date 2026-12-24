#!/usr/bin/env python3
"""Fail when a tool that a script downloads is behind its latest release.

Dependabot does not read versions in shell scripts. A release counts after COOLDOWN_DAYS, as in
.github/dependabot.yml. Bun must equal the version that the pinned claude-code-action uses.
Needs the GitHub CLI and GH_TOKEN. Exit codes: 0 current or held, 1 behind, 2 the check could not be done.
"""
import base64
import datetime
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
COOLDOWN_DAYS = 7
REVIEW_TOOLS = "action/claude-review/scripts/install-tools.sh"
LINT_TOOLS = "scripts/install-lint-tools.sh"
REVIEW_ACTION = "action/claude-review/action.yml"

# repository: (file, variable)
TOOLS = {
    "cli/cli": (REVIEW_TOOLS, "GH_CLI_VERSION"),
    "gitleaks/gitleaks": ("action/scan-secrets/scripts/scan-secrets.sh", "VERSION"),
    "Sparticuz/chromium": ("action/install-browsers/scripts/install-lambda-chromium.sh", "VERSION"),
    "rhysd/actionlint": (LINT_TOOLS, "ACTIONLINT_VERSION"),
    "koalaman/shellcheck": (LINT_TOOLS, "SHELLCHECK_VERSION"),
    "zizmorcore/zizmor": (LINT_TOOLS, "ZIZMOR_VERSION"),
}
# Tools that stay behind on purpose: a warning, not a failure.
HELD = {"Sparticuz/chromium": "a new version must first run on CodeBuild Lambda"}


class CheckError(Exception):
    pass


def gh_json(path):
    result = subprocess.run(["gh", "api", path], capture_output=True, text=True)
    if result.returncode != 0:
        raise CheckError(f"gh api {path}: {result.stderr.strip()}")
    return json.loads(result.stdout)


def find(pattern, text, what):
    match = re.search(pattern, text, re.MULTILINE)
    if not match:
        raise CheckError(f"cannot find {what}")
    return match.group(1)


def pinned(file, variable):
    text = (ROOT / file).read_text(encoding="utf-8")
    return find(rf"^{variable}=([0-9.]+)$", text, f"{variable} in {file}")


def number(version):
    return tuple(int(part) for part in version.split("."))


def latest(repository, now, fetch):
    """The highest stable version that is older than the cooldown."""
    limit = now - datetime.timedelta(days=COOLDOWN_DAYS)
    versions = [
        release["tag_name"].removeprefix("v")
        for release in fetch(f"repos/{repository}/releases?per_page=50")
        if not release["draft"] and not release["prerelease"]
        and re.fullmatch(r"v?\d+(\.\d+)+", release["tag_name"])
        and datetime.datetime.fromisoformat(release["published_at"].replace("Z", "+00:00")) <= limit
    ]
    if not versions:
        raise CheckError(f"{repository} has no stable release")
    return max(versions, key=number)


def bun_of_review_action(fetch):
    action = (ROOT / REVIEW_ACTION).read_text(encoding="utf-8")
    sha = find(r"anthropics/claude-code-action@([0-9a-f]{40})", action, f"claude-code-action in {REVIEW_ACTION}")
    content = fetch(f"repos/anthropics/claude-code-action/contents/action.yml?ref={sha}")["content"]
    return find(r"^\s*bun-version:\s*[\"']?([0-9.]+)", base64.b64decode(content).decode(), "bun-version")


def check(now, fetch=gh_json):
    """Return whether every tool is current or held, and print one line for each."""
    current = True
    for repository, (file, variable) in TOOLS.items():
        have, want = pinned(file, variable), latest(repository, now, fetch)
        if number(have) >= number(want):
            print(f"{repository} {have}: current")
        elif repository in HELD:
            print(f"::warning file={file},title=Tool versions::{repository} {have} is behind {want}, "
                  f"held: {HELD[repository]}")
        else:
            print(f"::error file={file},title=Tool versions::{repository} {have} is behind {want}")
            current = False
    have, want = pinned(REVIEW_TOOLS, "BUN_VERSION"), bun_of_review_action(fetch)
    if have == want:
        print(f"bun {have}: the version of claude-code-action")
    else:
        print(f"::error file={REVIEW_TOOLS},title=Tool versions::Bun {have} is not {want}, "
              "the version of the pinned claude-code-action")
        current = False
    return current


def main():
    try:
        return 0 if check(datetime.datetime.now(datetime.timezone.utc)) else 1
    except CheckError as error:
        print(f"::error title=Tool versions::{error}")
        return 2


if __name__ == "__main__":
    sys.exit(main())
