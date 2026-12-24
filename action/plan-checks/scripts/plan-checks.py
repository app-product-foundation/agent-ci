#!/usr/bin/env python3
"""Decide which parts of checks.yml run, and write one true/false output per part.

Two rules can leave a part out; everything else runs it:

- Path rules: on a pull request, a part with a path list runs only when a changed file matches. On a push
  they hold only for a tree that a run of this workflow already passed, on top of a push that passed.
- Reuse: on a push (and for the scheduled E2E), a part is skipped when a successful run of the same
  workflow in this repository already passed the same part, with the same settings, on the same tree.
  The secret scan is never reused: it covers the history, which a tree does not show.

Both fail safe: when a lookup fails or something is missing, the part runs. An invalid input fails
the step, and checks.yml runs its jobs when this one has no answer.

How a run records what it tested: checks.yml names a step of the Plan job after `marker` (the tree and
a digest of each part's settings). The jobs API returns that name together with each job's result, so
there is no artifact, and the commands of a product, which run in other jobs, cannot write it.
"""
import hashlib
import json
import os
import re
import sys
import unicodedata
import urllib.parse
import urllib.request

# Part -> the job's `name:` in checks.yml (tests/test_checks_workflow.py keeps them in step).
JOB_NAMES = {
    "checks": "Checks",
    "build": "Build",
    "secret-scan": "Secret scan",
    "e2e": "E2E",
    "audit": "Dependency audit",
}
PLAN_JOB = "Plan"
# Part or output -> the input that holds its path list.
PATH_INPUTS = {
    "checks": "product-paths",
    "build": "product-paths",
    "e2e": "e2e-paths",
    "audit": "audit-paths",
    "product": "product-paths",
    "infra": "infra-paths",
}
ENVIRONMENT = ["working-directory", "node-version", "runner", "codebuild-project", "codebuild-image"]
SETTINGS = {
    "checks": ENVIRONMENT + ["check-commands", "fetch-depth"],
    "build": ENVIRONMENT + ["build-commands", "fetch-depth"],
    "secret-scan": [],
    "e2e": ENVIRONMENT + ["e2e-directory", "e2e-browsers"],
    "audit": ENVIRONMENT + ["audit-commands"],
}
TRUSTED_EVENTS = {"pull_request", "push", "schedule", "workflow_dispatch"}
MARKER = re.compile(r"Tree ([0-9a-f]{40}|[0-9a-f]{64})((?: [a-z0-9-]+=[0-9a-f]{32})*)")
SHA = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")
MAX_RUNS = 20


class ConfigError(Exception):
    """An input of the caller is wrong."""


class LookupFailed(Exception):
    """GitHub did not give an answer that can be trusted."""


# --- Path rules ---------------------------------------------------------------------------------


def pattern_fault(glob):
    """Say why a pattern cannot match what its author meant, or return None.

    Such a pattern would silently match nothing, and a rule that matches nothing skips a check. Nothing is
    repaired: most of these characters can be part of a file name, so a wrong guess would be as silent.
    """
    if not glob:
        return "there is no path after !"
    if re.search(r"[{}?\\]", glob) or glob.startswith("!"):
        return "?, {}, \\ and a second ! are not supported"
    if any(unicodedata.category(char) in ("Cc", "Cf") for char in glob if char != "\t"):
        return "it contains an invisible character"
    if re.search(r"\s#", glob):
        return "a comment must be on its own line"
    if glob[0].isspace():
        return "there is a space after !"
    if glob.startswith("- "):
        return "it starts like a YAML list item, but the input is plain text, one pattern per line"
    if glob[0] in "\"'" or glob[-1] in "\"'":
        return "a quote at the start or the end is part of the pattern"
    if re.search(r"\*\*[\s,#]", glob):
        return "** must not be followed by a space, a comma or #; write one pattern per line"
    if any(segment in ("", ".", "..") for segment in glob.split("/")):
        return "an empty, . or .. segment (also a / at the start or the end) matches no path"
    if glob.endswith(","):
        return "it ends with a comma; write one pattern per line"
    return None


def parse_patterns(text, name):
    """Return [(regex, include)] for a newline-separated list; `#` starts a comment line."""
    patterns = []
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        include = not line.startswith("!")
        glob = line if include else line[1:]
        fault = pattern_fault(glob)
        if fault:
            raise ConfigError(
                f"{name}: unsupported pattern {line!r}: {fault}. Use paths from the repository root with * and "
                "**, for example apps/web/**, and ! to exclude. If the path really contains such a character, "
                "write * in its place."
            )
        patterns.append((glob_regex(glob), include))
    if patterns and not patterns[0][1]:
        raise ConfigError(f"{name}: the first pattern must not start with !, or nothing can match.")
    return patterns


def glob_regex(glob):
    out = []
    for token in re.findall(r"\*\*/|\*\*|\*|[^*]+", glob):
        out.append({"**/": "(?:.*/)?", "**": ".*", "*": "[^/]*"}.get(token) or re.escape(token))
    return re.compile("".join(out), re.DOTALL)


def matches(path, patterns):
    """The last matching pattern decides, as in `on.<event>.paths`."""
    result = False
    for regex, include in patterns:
        if regex.fullmatch(path):
            result = include
    return result


# --- GitHub ---------------------------------------------------------------------------------------


class GitHub:
    def __init__(self, repository, token, api_url="https://api.github.com"):
        self.base = f"{api_url}/repos/{repository}"
        self.token = token
        self.answers = {}

    def get(self, path, **query):
        """GET an API path of the repository. Each answer is kept, so all rules see the same state."""
        url = f"{self.base}/{path}" + (f"?{urllib.parse.urlencode(query)}" if query else "")
        if url not in self.answers:
            self.answers[url] = self.request(url)
        return self.answers[url]

    def request(self, url):
        request = urllib.request.Request(url, headers={
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {self.token}",
            "User-Agent": "agent-ci-plan-checks",
        })
        with urllib.request.urlopen(request, timeout=20) as response:
            return json.load(response)


def guarded(function, *args):
    """Turn any failure of a lookup, or an answer of another shape, into LookupFailed."""
    try:
        return function(*args)
    except LookupFailed:
        raise
    except Exception as error:  # noqa: BLE001 - whatever goes wrong here, the checks must run
        raise LookupFailed(f"{type(error).__name__}: {error}") from error


def read_commit(github, sha):
    """Return (tree SHA, parent SHAs)."""
    if not SHA.fullmatch(sha or "") or not sha.strip("0"):
        raise LookupFailed(f"no usable commit ({sha!r})")
    commit = github.get(f"git/commits/{sha}")
    tree = commit["tree"]["sha"]
    if not SHA.fullmatch(tree):
        raise LookupFailed("the commit has no tree")
    return tree, [parent["sha"] for parent in commit["parents"]]


def read_files(github, tree):
    answer = github.get(f"git/trees/{tree}", recursive=1)
    if answer["truncated"] is not False:
        raise LookupFailed("the file list is too long for the API")
    return {entry["path"]: (entry["mode"], entry["sha"]) for entry in answer["tree"] if entry["type"] != "tree"}


def changed_paths(github, base_tree, head_tree):
    """Paths that were added, removed or changed. A rename counts as both of its paths."""
    if base_tree == head_tree:
        return set()
    base, head = read_files(github, base_tree), read_files(github, head_tree)
    return {path for path in base.keys() | head.keys() if base.get(path) != head.get(path)}


def successful_runs(github, context, head_sha):
    """Successful runs of this workflow file in this repository for a head commit, newest first."""
    runs = github.get("actions/runs", head_sha=head_sha, status="success", per_page=100)["workflow_runs"]
    trusted = [
        run for run in runs
        if run["conclusion"] == "success"
        and run["status"] == "completed"
        and run["head_sha"] == head_sha
        and run["path"].split("@")[0] == context["workflow_path"]
        and run["event"] in TRUSTED_EVENTS
        and run["repository"]["full_name"] == context["repository"]
        # A fork's pull request runs here with the fork's own workflow file.
        and (run["head_repository"] or {}).get("full_name") == context["repository"]
        and str(run["id"]) != context["run_id"]
    ]
    if any(run["event"] == "pull_request" for run in trusted):
        # The workflow file of a pull request comes from its merge into its base, and the API does not
        # say which base that was. A pull request of this head into another base could bring a file that
        # passes without checking, so one that did not succeed makes all of them count for nothing.
        answer = github.get("actions/runs", head_sha=head_sha, event="pull_request", per_page=100)
        same_file = [run for run in answer["workflow_runs"] if run["path"].split("@")[0] == context["workflow_path"]]
        if answer["total_count"] > len(answer["workflow_runs"]) or any(
                run["conclusion"] != "success" for run in same_file):
            trusted = [run for run in trusted if run["event"] != "pull_request"]
    # The oldest runs matter too: on a quiet branch, the run that passed comes before many that skipped.
    half = MAX_RUNS // 2
    return trusted if len(trusted) <= MAX_RUNS else trusted[:half] + trusted[-half:]


def read_markers(github, run):
    """Yield (tree, digests, results) for each Plan job of the run; results maps part -> conclusion."""
    answer = github.get(f"actions/runs/{run['id']}/jobs", filter="latest", per_page=100)
    jobs = answer["jobs"]
    if answer["total_count"] > len(jobs):
        return
    for plan in jobs:
        caller, separator, name = plan["name"].rpartition(" / ")
        if name != PLAN_JOB or plan["conclusion"] != "success":
            continue
        found = [MARKER.fullmatch(step["name"]) for step in plan["steps"] if step["conclusion"] == "success"]
        found = [match for match in found if match]
        if len(found) != 1:
            continue
        results = {}
        for part, job_name in JOB_NAMES.items():
            same = [job["conclusion"] for job in jobs if job["name"] == caller + separator + job_name]
            results[part] = same[0] if len(same) == 1 else None
        yield found[0][1], dict(item.split("=") for item in found[0][2].split()), results


# --- The plan ---------------------------------------------------------------------------------------


def shared_workflow_version(job, sha):
    """The commit of checks.yml, or "local" when the tree itself contains it. None when unknown."""
    version = job.get("workflow_sha")
    if not version:
        return None
    return "local" if version == sha else version


def digest(part, inputs, commands, version):
    settings = {name: inputs[name] for name in SETTINGS[part]}
    if part == "e2e":
        settings["commands"] = commands
    text = json.dumps({"format": 1, "workflow": version, "part": part, "settings": settings}, sort_keys=True)
    return hashlib.sha256(text.encode()).hexdigest()[:32]


def previous_push_passed(github, context, before):
    """Whether the branch was fully checked before this push, so that only its changes matter."""
    for run in successful_runs(github, context, before):
        if run["event"] == "push" and run["head_branch"] == context["ref_name"]:
            if any(True for _ in read_markers(github, run)):
                return True
    return False


def records_of_tree(github, context, tree, parents):
    """Yield (run, digests, results) of the trusted runs that tested this tree."""
    # The commit itself, then the merged heads: a merge commit's pull request ran on its second parent.
    for sha in [context["sha"], *parents[1:]]:
        for run in successful_runs(github, context, sha):
            for tested_tree, digests, results in read_markers(github, run):
                if tested_tree == tree:
                    yield run, digests, results


def make_plan(github, context, inputs, event, warn=lambda message: None):
    """Return (outputs, reasons). `reasons` maps each part to a sentence for the job summary."""
    patterns = {name: parse_patterns(inputs[name], name) for name in sorted(set(PATH_INPUTS.values()))}
    if not inputs["check-commands"].strip():
        raise ConfigError("check-commands is empty.")
    if inputs["codebuild-project"] and inputs["e2e-browsers"].split() not in ([], ["chromium"]):
        raise ConfigError("e2e-browsers: only chromium runs on CodeBuild Lambda.")

    name = context["event_name"]
    cron = event.get("schedule") if name == "schedule" else None
    scheduled = {part for part, key in (("e2e", "e2e-schedule"), ("audit", "audit-schedule"))
                 if cron and inputs[key] == cron}
    everything = inputs["run-all"] or not (name in ("pull_request", "push") or scheduled)
    full = everything or "e2e" in scheduled
    e2e_commands = (full and inputs["e2e-full-commands"].strip()) or inputs["e2e-commands"].strip()

    configured = {
        "checks": True,
        "build": bool(inputs["build-commands"].strip()),
        "secret-scan": inputs["secret-scan"],
        "e2e": bool(e2e_commands),
        "audit": bool(inputs["audit-commands"].strip()),
    }
    wanted, reasons = {}, {}
    for part, on in configured.items():
        wanted[part] = on and (everything or not scheduled or part in scheduled)
        reasons[part] = "runs" if wanted[part] else "not part of this schedule" if on else "not configured"
    outputs = {"product": True, "infra": True}

    tree, parents = None, []
    try:
        tree, parents = guarded(read_commit, github, context["sha"])
    except LookupFailed as error:
        warn(f"Could not read the commit, so every check runs: {error}")

    # Path rules.
    if tree and name in ("pull_request", "push") and not everything:
        try:
            if name == "pull_request":
                # GITHUB_SHA is the merge commit; its first parent is the base branch.
                if len(parents) != 2:
                    raise LookupFailed("the pull request has no merge commit")
                base = parents[0]
            else:
                base = event.get("before") or ""
                if not SHA.fullmatch(base) or not base.strip("0"):
                    raise LookupFailed("the push has no previous commit")
                if not guarded(previous_push_passed, github, context, base):
                    raise LookupFailed(f"{base[:12]}, the previous commit, has no successful run of this workflow")
                if not guarded(lambda: any(True for _ in records_of_tree(github, context, tree, parents))):
                    raise LookupFailed("no successful run tested this tree")
            changed = guarded(lambda: changed_paths(github, read_commit(github, base)[0], tree))
        except LookupFailed as error:
            warn(f"The path rules do not apply: {error}")
        else:
            def touched(key):
                rules = patterns[PATH_INPUTS[key]]
                # A change to the caller changes the checks themselves.
                return not rules or context["workflow_path"] in changed or any(matches(p, rules) for p in changed)

            outputs = {key: touched(key) for key in outputs}
            for part in wanted:
                if wanted[part] and part in PATH_INPUTS and not touched(part):
                    wanted[part] = False
                    reasons[part] = f"skipped: no changed file matches {PATH_INPUTS[part]}"

    # Reuse. The secret scan depends on the history, and a scheduled audit on the day.
    marker = "Tree not recorded"
    version = shared_workflow_version(context["job"], context["sha"])
    if not version:
        warn("The commit of the shared workflow is unknown, so no result is reused.")
    if tree and version:
        digests = {part: digest(part, inputs, e2e_commands, version) for part in wanted if wanted[part]}
        marker = " ".join([f"Tree {tree}", *(f"{part}={value}" for part, value in digests.items())])
        open_parts = {part for part in digests if part != "secret-scan" and not (scheduled and part == "audit")}
        if not everything and name in ("push", "schedule"):
            try:
                guarded(reuse, github, context, tree, parents, digests, open_parts, wanted, reasons)
            except LookupFailed as error:
                warn(f"Could not look up earlier runs, so the remaining checks run: {error}")

    outputs.update(wanted)
    outputs["e2e-full"] = bool(full and inputs["e2e-full-commands"].strip())
    outputs["marker"] = marker
    return outputs, reasons


def reuse(github, context, tree, parents, digests, open_parts, wanted, reasons):
    """Clear `wanted` for each open part that an earlier run passed on this tree."""
    if not open_parts:
        return
    for run, tested_digests, results in records_of_tree(github, context, tree, parents):
        for part in sorted(open_parts):
            if tested_digests.get(part) == digests[part] and results[part] == "success":
                wanted[part] = False
                reasons[part] = f"skipped: passed on the same tree in run {run['id']}"
                open_parts.discard(part)
        if not open_parts:
            return


def escape(message):
    return str(message).replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")


def main():
    env = os.environ
    try:
        with open(env["GITHUB_EVENT_PATH"], encoding="utf-8") as file:
            event = json.load(file)
        # GITHUB_WORKFLOW_REF is <owner>/<repo>/<path>@<ref> of the caller.
        workflow_path = env["GITHUB_WORKFLOW_REF"].split("@")[0].split("/", 2)[2]
        context = {
            "event_name": env["GITHUB_EVENT_NAME"],
            "sha": env["GITHUB_SHA"],
            "ref_name": env["GITHUB_REF_NAME"],
            "repository": env["GITHUB_REPOSITORY"],
            "run_id": env["GITHUB_RUN_ID"],
            "workflow_path": workflow_path,
            "job": json.loads(env["JOB_CONTEXT"]),
        }
        github = GitHub(context["repository"], env["GH_TOKEN"], env.get("GITHUB_API_URL", "https://api.github.com"))
        outputs, reasons = make_plan(
            github, context, json.loads(env["WORKFLOW_INPUTS"]), event,
            warn=lambda message: print(f"::notice title=Plan::{escape(message)}"),
        )
    except ConfigError as error:
        print(f"::error title=Plan::{escape(error)}")
        return 1
    with open(env["GITHUB_OUTPUT"], "a", encoding="utf-8") as file:
        for key, value in outputs.items():
            file.write(f"{key}={str(value).lower() if isinstance(value, bool) else value}\n")
    lines = ["| Check | Plan |", "|---|---|"] + [f"| {JOB_NAMES[part]} | {why} |" for part, why in reasons.items()]
    print("\n".join(lines))
    if env.get("GITHUB_STEP_SUMMARY"):
        with open(env["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as file:
            file.write("\n".join(lines) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
