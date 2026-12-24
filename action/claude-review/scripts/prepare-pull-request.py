#!/usr/bin/env python3
"""Write what a review lane reads about the pull request to files, so that Claude needs no command.

Claude gets file tools only. A shell command, even one limited to `gh pr view`, can print the
environment, which holds the job's tokens, and can contact other hosts.

Files in --output-dir:
  pull-request.md               title, author, branches, labels, closing issues and body
  changed-files.txt             added and deleted lines per file; "-" for a file Git calls binary
  pull-request.diff             the diff from the merge base to the head
  issue-<owner>-<repo>-<n>.md   each Issue the pull request closes

Anyone can comment on a public repository, so an Issue's comments are written only when their author
has a role in it (TRUSTED_ASSOCIATIONS); the file says how many were left out. Bodies and comments are
quoted with "> ", so that their text cannot pass for a heading of this script, such as a comment of the owner. An Issue that cannot be
read, for example in another private repository, gets a file that says so.

Usage: prepare-pull-request.py --repository <owner/repo> --pr-number <n> --base-sha <sha>
       --head-sha <sha> --workspace <checkout> --output-dir <dir>
GH_TOKEN is the token gh reads with.
"""
import argparse
import json
import re
import subprocess
import sys
import time
from pathlib import Path

SHA = re.compile(r"[0-9a-f]{40}")
REPOSITORY = re.compile(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+")
TRUSTED_ASSOCIATIONS = {"OWNER", "MEMBER", "COLLABORATOR"}
PR_FIELDS = "number,title,body,author,baseRefName,headRefName,labels,closingIssuesReferences"
ISSUE_FIELDS = "number,title,body,author,state,labels,comments"
ATTEMPTS = 3


class PrepareError(Exception):
    pass


def gh_json(*args):
    """Run a gh command that prints JSON, with retries, or raise PrepareError."""
    for attempt in range(1, ATTEMPTS + 1):
        done = subprocess.run(["gh", *args], capture_output=True, text=True, encoding="utf-8")
        if done.returncode == 0:
            return json.loads(done.stdout)
        if attempt < ATTEMPTS:
            time.sleep(2 * attempt)
    raise PrepareError(f"gh {' '.join(args[:2])} failed: {done.stderr.strip()}")


def git_diff(workspace, base_sha, head_sha, *options):
    # The checkout is the pull request's, and it must not be able to hide a change from the review:
    # - .gitattributes can mark files `-diff`, so attributes come from the base commit. An older Git
    #   without --attr-source fails here, which is better than a diff with holes.
    # - .gitmodules can set `ignore = all`, so submodule changes are always shown.
    # core.quotePath=false keeps a path that is not ASCII as it is, so that Claude can open the file.
    done = subprocess.run(
        ["git", "-C", workspace, "-c", "core.quotePath=false", f"--attr-source={base_sha}", "diff",
         "--no-color", "--no-ext-diff", "--no-textconv", "--ignore-submodules=none", *options, f"{base_sha}...{head_sha}"],
        capture_output=True,
    )
    if done.returncode != 0:
        raise PrepareError(f"git diff failed: {done.stderr.decode(errors='replace').strip()}")
    return done.stdout


def login(item):
    return (item.get("author") or {}).get("login") or "unknown"


def labels(item):
    return ", ".join(label["name"] for label in item.get("labels") or []) or "none"


def quoted(text):
    return "\n".join(f"> {line}" for line in (text or "(empty)").splitlines())


def closing_issues(pull_request):
    """The (repository, number) pairs of the Issues the pull request closes."""
    return [
        (f"{issue['repository']['owner']['login']}/{issue['repository']['name']}", issue["number"])
        for issue in pull_request.get("closingIssuesReferences") or []
    ]


def pull_request_text(pull_request):
    closing = ", ".join(f"{repository}#{number}" for repository, number in closing_issues(pull_request))
    return "\n".join([
        f"# Pull request #{pull_request['number']}: {pull_request['title']}",
        "",
        f"- Author: {login(pull_request)}",
        f"- Branches: {pull_request['headRefName']} into {pull_request['baseRefName']}",
        f"- Labels: {labels(pull_request)}",
        f"- Closes: {closing or 'no Issue'}",
        "",
        "## Body",
        "",
        quoted(pull_request.get("body")),
        "",
    ])


def issue_text(repository, issue):
    comments = issue.get("comments") or []
    trusted = [c for c in comments if c.get("authorAssociation") in TRUSTED_ASSOCIATIONS]
    lines = [
        f"# Issue {repository}#{issue['number']}: {issue['title']}",
        "",
        f"- Author: {login(issue)}",
        f"- State: {issue['state']}",
        f"- Labels: {labels(issue)}",
        f"- Comments left out, because their author has no role in the repository: {len(comments) - len(trusted)}",
        "",
        "## Body",
        "",
        quoted(issue.get("body")),
        "",
    ]
    for comment in trusted:
        lines += [f"## Comment by {login(comment)}, {comment.get('createdAt', '')}", "", quoted(comment["body"]), ""]
    return "\n".join(lines)


def prepare(args, fetch=gh_json):
    if not REPOSITORY.fullmatch(args.repository):
        raise PrepareError(f"bad repository {args.repository!r}")
    if not re.fullmatch(r"[1-9][0-9]*", args.pr_number):
        raise PrepareError(f"bad pull request number {args.pr_number!r}")
    for sha in (args.base_sha, args.head_sha):
        if not SHA.fullmatch(sha):
            raise PrepareError(f"not a full commit SHA: {sha!r}")
    output = Path(args.output_dir)
    output.mkdir(parents=True, exist_ok=True)

    for name, options in (("changed-files.txt", ["--numstat"]), ("pull-request.diff", [])):
        (output / name).write_bytes(git_diff(args.workspace, args.base_sha, args.head_sha, *options))

    pull_request = fetch("pr", "view", args.pr_number, "--repo", args.repository, "--json", PR_FIELDS)
    (output / "pull-request.md").write_text(pull_request_text(pull_request), encoding="utf-8")

    for repository, number in closing_issues(pull_request):
        try:
            text = issue_text(repository, fetch(
                "issue", "view", str(number), "--repo", repository, "--json", ISSUE_FIELDS))
        except PrepareError as error:
            print(f"::warning title=Claude review::Issue {repository}#{number} could not be read")
            print(error)
            text = f"# Issue {repository}#{number}\n\nThis Issue could not be read with the job's token.\n"
        name = f"issue-{repository.replace('/', '-')}-{number}.md"
        (output / name).write_text(text, encoding="utf-8")
    return sorted(path.name for path in output.iterdir())


def main(argv=None, fetch=gh_json):
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    for name in ("repository", "pr-number", "base-sha", "head-sha", "workspace", "output-dir"):
        parser.add_argument(f"--{name}", required=True)
    args = parser.parse_args(argv)
    try:
        names = prepare(args, fetch)
    except PrepareError as error:
        text = str(error).replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")
        print(f"::error title=Claude review::{text}")
        return 1
    print("Prepared for the review: " + ", ".join(names))
    return 0


if __name__ == "__main__":
    sys.exit(main())
