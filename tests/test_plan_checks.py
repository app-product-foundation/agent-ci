"""Tests for the path rules and the identical-tree rule of action/plan-checks/scripts/plan-checks.py.

Run from the repository root: python3 -m unittest discover -s tests
"""
import copy
import importlib.util
import json
import os
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "action/plan-checks/scripts/plan-checks.py"

spec = importlib.util.spec_from_file_location("plan_checks", SCRIPT)
plan_checks = importlib.util.module_from_spec(spec)
spec.loader.exec_module(plan_checks)

REPO = "example/product"
WORKFLOW = ".github/workflows/ci.yml"
SHARED = "f" * 40  # the commit of checks.yml that the caller pinned


def sha(name):
    return (name.encode().hex() + "0" * 40)[:40]


BASE, HEAD, MERGE, PUSHED = sha("base"), sha("head"), sha("prmerge"), sha("pushed")
BASE_TREE, NEW_TREE = sha("basetree"), sha("newtree")

INPUTS = {
    "check-commands": "pnpm lint\npnpm test\npnpm build",
    "build-commands": "",
    "working-directory": ".",
    "node-version": "",
    "fetch-depth": 1,
    "product-paths": "",
    "secret-scan": True,
    "e2e-commands": "pnpm e2e",
    "e2e-full-commands": "pnpm e2e:full",
    "e2e-paths": "apps/web/**",
    "e2e-schedule": "0 18 * * *",
    "e2e-directory": ".",
    "e2e-browsers": "chromium",
    "audit-commands": "pnpm audit",
    "audit-paths": "**/pnpm-lock.yaml",
    "audit-schedule": "0 1 * * 1",
    "infra-paths": "infra/**\n!**/*.md",
    "run-all": False,
    "runner": '"ubuntu-latest"',
    "codebuild-project": "",
    "codebuild-image": "arm-lambda-nodejs24",
}
PARTS = ["checks", "build", "secret-scan", "e2e", "audit"]
EVERYTHING = ["checks", "secret-scan", "e2e", "audit"]  # without Build, which INPUTS does not configure


class FakeGitHub:
    """Serves commits, trees, runs and jobs; raises for an unknown path, as the API would."""

    def __init__(self):
        self.commits = {
            BASE: (BASE_TREE, [sha("older")]),
            HEAD: (sha("headtree"), [BASE]),
            MERGE: (NEW_TREE, [BASE, HEAD]),
            PUSHED: (NEW_TREE, [BASE, HEAD]),
        }
        self.trees = {BASE_TREE: {"README.md": "1"}, NEW_TREE: {"README.md": "1", "src/a.ts": "2"}}
        self.truncated = False
        self.runs, self.jobs, self.fail, self.unlisted = [], {}, "", 0

    def get(self, path, **query):
        if self.fail and self.fail in path:
            raise urllib.error.URLError("down")
        kind, _, rest = path.partition("/")
        if path.startswith("git/commits/"):
            tree, parents = self.commits[path.rpartition("/")[2]]
            return {"tree": {"sha": tree}, "parents": [{"sha": parent} for parent in parents]}
        if path.startswith("git/trees/"):
            files = self.trees[path.rpartition("/")[2]]
            entries = [{"path": p, "type": "blob", "mode": "100644", "sha": s} for p, s in files.items()]
            return {"truncated": self.truncated, "tree": entries}
        if path == "actions/runs":
            # Newest first. `status` is not applied, so the script must check the conclusion itself.
            runs = [run for run in reversed(self.runs) if run["head_sha"] == query["head_sha"]
                    and query.get("event", run["event"]) == run["event"]]
            return {"total_count": len(runs) + self.unlisted, "workflow_runs": runs[:query["per_page"]]}
        if path.endswith("/jobs"):
            jobs = self.jobs[int(path.split("/")[2])]
            return {"total_count": len(jobs), "jobs": jobs}
        raise AssertionError(path)

    def add_run(self, head_sha, marker, caller="checks / ", results=None, **changes):
        run = {
            "id": 100 + len(self.runs), "status": "completed", "conclusion": "success", "event": "pull_request",
            "head_sha": head_sha, "head_branch": "topic", "path": WORKFLOW,
            "repository": {"full_name": REPO}, "head_repository": {"full_name": REPO},
        }
        run.update(changes)
        self.runs.append(run)
        steps = [{"name": "Set up job", "conclusion": "success"}, {"name": marker, "conclusion": "success"}]
        jobs = [{"name": f"{caller}Plan", "conclusion": "success", "steps": steps}]
        for part, name in plan_checks.JOB_NAMES.items():
            conclusion = (results or {}).get(part, "success" if f" {part}=" in marker else "skipped")
            jobs.append({"name": caller + name, "conclusion": conclusion, "steps": []})
        self.jobs[run["id"]] = jobs
        return run


class PlanTestCase(unittest.TestCase):
    def setUp(self):
        self.github = FakeGitHub()
        self.inputs = copy.deepcopy(INPUTS)
        self.warnings = []
        self.job = {"workflow_sha": SHARED}

    def plan(self, event_name, event=None, commit=None):
        context = {
            "event_name": event_name,
            "sha": commit or (MERGE if event_name == "pull_request" else PUSHED),
            "ref_name": "main", "repository": REPO, "run_id": "1", "workflow_path": WORKFLOW, "job": self.job,
        }
        if event is None:
            event = {"before": BASE} if event_name == "push" else {}
        self.outputs, self.reasons = plan_checks.make_plan(
            self.github, context, self.inputs, event, self.warnings.append)
        return [part for part in PARTS if self.outputs[part]]

    def verify_base(self, **changes):
        """The previous push of the branch passed, so the path rules apply to the next push."""
        self.github.add_run(BASE, f"Tree {BASE_TREE} checks={'0' * 32}",
                            **{"event": "push", "head_branch": "main", **changes})

    def pass_pull_request(self, **changes):
        """The pull request ran and passed; returns its run."""
        self.assertIn("checks", self.plan("pull_request"))
        return self.github.add_run(HEAD, self.outputs["marker"], **changes)

    def change(self, *paths):
        self.github.trees[NEW_TREE] = {**self.github.trees[BASE_TREE], **{path: "changed" for path in paths}}


class PatternTest(unittest.TestCase):
    def match(self, path, text):
        return plan_checks.matches(path, plan_checks.parse_patterns(text, "paths"))

    def test_globs(self):
        for path, glob, expected in [
            ("apps/web/src/a.tsx", "apps/web/**", True),
            ("apps/website/a.tsx", "apps/web/**", False),
            ("pnpm-lock.yaml", "**/pnpm-lock.yaml", True),
            ("infra/iam/pnpm-lock.yaml", "**/pnpm-lock.yaml", True),
            ("infra/xpnpm-lock.yaml", "**/pnpm-lock.yaml", False),
            ("README.md", "*.md", True),
            ("docs/README.md", "*.md", False),
            ("docs/a/b.md", "docs/**/*.md", True),
            ("docs/b.md", "docs/**/*.md", True),
            (".github/workflows/ci.yml", "**", True),
            ("app/[locale]/page.tsx", "app/[locale]/**", True),
            ("app/l/page.tsx", "app/[locale]/**", False),
            ("docs/記事 1.md", "docs/**", True),
            ("a.b", "a+b", False),
        ]:
            with self.subTest(path=path, glob=glob):
                self.assertEqual(self.match(path, glob), expected)

    def test_the_last_matching_pattern_decides(self):
        rules = "**\n!docs/**\ndocs/spec/**"
        self.assertTrue(self.match("src/a.ts", rules))
        self.assertFalse(self.match("docs/a.md", rules))
        self.assertTrue(self.match("docs/spec/a.md", rules))

    def test_comments_and_empty_lines_are_ignored(self):
        self.assertEqual(plan_checks.parse_patterns("\n# note\n  \n", "paths"), [])

    def test_patterns_that_would_silently_never_match_are_rejected(self):
        for text in ["{a,b}/**", "a?.ts", "/apps/**", "./apps/**", "apps/web/", "!docs/**", "!", "a\\b", "!!a"]:
            with self.subTest(text=text), self.assertRaises(plan_checks.ConfigError):
                plan_checks.parse_patterns(text, "paths")

    def test_malformed_lines_are_rejected_with_the_reason(self):
        for text, reason in [
            ("apps/web/** # UI", "comment"),
            ("apps/web/**\t# UI", "comment"),
            ("apps/web/a.ts #UI", "comment"),
            ("**\n!docs/** # prose", "comment"),
            ("apps/web/**#UI", "** must"),
            ("apps/web/** // UI", "** must"),
            ("apps/web/** packages/**", "** must"),
            ("apps/web/**, packages/**", "** must"),
            ("apps/web/*.ts,", "comma"),
            ('"apps/web/**"', "quote"),
            ("'apps/web/**'", "quote"),
            ("apps/web/**'", "quote"),
            ("**\n!'docs/**'", "quote"),
            ("- apps/web/**", "list"),
            ("**\n! docs/**", "space after !"),
            ("apps//web/**", "segment"),
            ("apps/./web/**", "segment"),
            ("../web/**", "segment"),
            (".", "segment"),
            ("**\n!./docs/**", "segment"),
            ("\ufeffapps/web/**", "invisible"),
            ("apps/web\u200b/**", "invisible"),
        ]:
            with self.subTest(text=text):
                with self.assertRaises(plan_checks.ConfigError) as caught:
                    plan_checks.parse_patterns(text, "e2e-paths")
                self.assertIn(reason, str(caught.exception))
                self.assertIn("e2e-paths", str(caught.exception))

    def test_legal_characters_in_a_path_still_match(self):
        for path, glob in [
            ("src/C#/a.cs", "src/C#/**"),
            ("src/#app/a.ts", "src/#app/**"),
            ("#notes/a.md", "*notes/**"),
            ("docs/Issue #1.md", "docs/Issue*1.md"),  # the way to write a space before #
            ("docs/it's, a - b.md", "docs/it's, a - b.md"),
            ("docs/My notes.md", "docs/My notes.md"),
            (".github/a.yml", ".github/**"),
            ("app/..rest/a.ts", "app/..rest/**"),
            ("a.test.ts", "**.ts"),
        ]:
            with self.subTest(path=path, glob=glob):
                self.assertTrue(self.match(path, glob))

    def test_line_endings_and_outer_spaces_do_not_matter(self):
        rules = "  apps/web/**  \r\n!apps/web/*.md\t\r\n\r\n# note\r\n"
        self.assertTrue(self.match("apps/web/a.ts", rules))
        self.assertFalse(self.match("apps/web/a.md", rules))


class PathRuleTest(PlanTestCase):
    def test_pull_request_without_matching_paths(self):
        self.assertEqual(self.plan("pull_request"), ["checks", "secret-scan"])
        self.assertEqual((self.outputs["product"], self.outputs["infra"]), (True, False))
        self.assertEqual(self.warnings, [])

    def test_matching_paths(self):
        for path, part in [("apps/web/a.tsx", "e2e"), ("pnpm-lock.yaml", "audit")]:
            with self.subTest(path=path):
                self.change(path)
                self.assertEqual(self.plan("pull_request"), ["checks", "secret-scan", part])

    def test_a_deleted_file_counts(self):
        self.github.trees[BASE_TREE]["apps/web/old.tsx"] = "3"
        self.assertIn("e2e", self.plan("pull_request"))

    def test_a_mode_change_counts(self):
        files = plan_checks.read_files
        with mock.patch.object(plan_checks, "read_files", lambda github, tree: {
                "apps/web/run.sh": ("100755" if tree == NEW_TREE else "100644", "1"), **files(github, tree)}):
            self.assertIn("e2e", self.plan("pull_request"))

    def test_a_trailing_comment_never_skips_a_check(self):
        self.change("apps/web/a.tsx")
        self.inputs = {**INPUTS, "e2e-paths": "apps/web/** # UI"}
        with self.assertRaisesRegex(plan_checks.ConfigError, "e2e-paths: .*comment"):
            self.plan("pull_request")

    def test_infra_output(self):
        self.change("infra/index.ts")
        self.plan("pull_request")
        self.assertTrue(self.outputs["infra"])
        self.change("infra/README.md")
        self.plan("pull_request")
        self.assertFalse(self.outputs["infra"])

    def test_product_paths_skip_checks_and_build_but_not_the_secret_scan(self):
        self.inputs.update({"product-paths": "**\n!docs/**", "build-commands": "pnpm build"})
        self.change("docs/a.md")
        self.assertEqual(self.plan("pull_request"), ["secret-scan"])
        self.assertFalse(self.outputs["product"])
        self.change("docs/a.md", "src/a.ts")
        self.assertEqual(self.plan("pull_request"), ["checks", "build", "secret-scan"])

    def test_a_change_to_the_caller_runs_everything(self):
        self.inputs["product-paths"] = "src/**"
        self.change(WORKFLOW)
        self.assertEqual(self.plan("pull_request"), EVERYTHING)
        self.assertTrue(self.outputs["infra"])

    def test_no_path_list_means_always(self):
        self.inputs.update({"e2e-paths": "", "infra-paths": ""})
        self.assertIn("e2e", self.plan("pull_request"))
        self.assertTrue(self.outputs["infra"])

    def test_everything_runs_when_the_change_is_unknown(self):
        def truncated():
            self.github.truncated = True

        def no_merge_commit():
            self.github.commits[MERGE] = (NEW_TREE, [BASE])

        def api_down():
            self.github.fail = "git/trees"

        def commit_unreadable():
            self.github.fail = "git/commits"

        for break_it in (truncated, no_merge_commit, api_down, commit_unreadable):
            with self.subTest(break_it.__name__):
                self.setUp()
                break_it()
                self.assertEqual(self.plan("pull_request"), EVERYTHING)
                self.assertTrue(self.outputs["infra"] and self.outputs["product"])
                self.assertTrue(self.warnings)

    def test_push_uses_the_path_rules_only_after_a_passing_push(self):
        # Without this, a push that touches no UI would deploy the UI that failed E2E one push earlier.
        self.pass_pull_request()
        self.assertEqual(self.plan("push"), ["secret-scan", "e2e", "audit"])
        self.verify_base()
        self.assertEqual(self.plan("push"), ["secret-scan"])
        for changes in ({"event": "pull_request"}, {"head_branch": "topic"}, {"conclusion": "failure"},
                        {"path": ".github/workflows/other.yml"}, {"marker": "Tree not recorded"}):
            with self.subTest(changes):
                self.setUp()
                self.pass_pull_request()
                marker = changes.pop("marker", None)
                self.verify_base(**changes)
                if marker:
                    self.github.jobs[101][0]["steps"][1]["name"] = marker
                self.assertEqual(self.plan("push"), ["secret-scan", "e2e", "audit"])

    def test_push_of_an_untested_tree_runs_everything(self):
        self.verify_base()
        self.assertEqual(self.plan("push"), EVERYTHING)
        self.assertTrue(self.outputs["infra"])

    def test_push_of_a_documentation_pull_request(self):
        self.inputs.update({"product-paths": "**\n!docs/**", "secret-scan": False})
        self.verify_base()
        self.change("docs/a.md")
        self.assertEqual(self.plan("pull_request"), [])
        self.github.add_run(HEAD, self.outputs["marker"])
        self.assertEqual(self.plan("push"), [])
        self.assertFalse(self.outputs["product"])

    def test_new_branch_or_missing_before(self):
        for event in ({"before": "0" * 40}, {}, {"before": None}):
            with self.subTest(event):
                self.assertIn("e2e", self.plan("push", event))


class ReuseTest(PlanTestCase):
    def setUp(self):
        super().setUp()
        self.verify_base()

    def test_push_of_the_tree_that_the_pull_request_passed(self):
        run = self.pass_pull_request()
        self.assertEqual(self.plan("push"), ["secret-scan"])
        self.assertIn(str(run["id"]), self.reasons["checks"])
        self.assertTrue(self.outputs["product"])  # the deploy still knows that the product changed

    def test_reuse_works_for_a_nested_or_top_level_caller(self):
        for caller in ("Lint / Test / ", "a / b / ", ""):
            with self.subTest(caller):
                self.setUp()
                self.pass_pull_request(caller=caller)
                self.assertEqual(self.plan("push"), ["secret-scan"])

    def test_pull_requests_and_unknown_events_never_reuse(self):
        self.pass_pull_request()
        self.assertIn("checks", self.plan("pull_request"))
        for event_name in ("workflow_dispatch", "merge_group", "release"):
            self.assertEqual(self.plan(event_name), EVERYTHING)

    def test_run_all_disables_every_rule(self):
        self.pass_pull_request()
        self.inputs["run-all"] = True
        self.assertEqual(self.plan("push"), EVERYTHING)
        self.assertTrue(self.outputs["e2e-full"])
        self.assertTrue(self.outputs["infra"])

    def test_untrusted_runs(self):
        for changes in (
            {"conclusion": "failure"}, {"conclusion": None}, {"status": "in_progress"},
            {"event": "pull_request_target"}, {"event": "workflow_run"},
            {"path": ".github/workflows/other.yml"}, {"path": WORKFLOW + ".yml"},
            {"head_repository": {"full_name": "someone/product"}}, {"head_repository": None},
            {"repository": {"full_name": "someone/product"}},
            {"id": 1},  # this run itself
        ):
            with self.subTest(changes):
                self.setUp()
                self.pass_pull_request(**changes)
                self.assertEqual(self.plan("push"), EVERYTHING)

    def test_a_pull_request_run_that_did_not_succeed_spoils_the_others_of_its_head(self):
        # The same head in a pull request into another base can run another workflow file.
        for conclusion in ("failure", "cancelled", None):
            with self.subTest(conclusion):
                self.setUp()
                self.pass_pull_request()
                self.github.add_run(HEAD, "Tree not recorded", conclusion=conclusion)
                self.assertEqual(self.plan("push"), EVERYTHING)
        self.setUp()
        self.pass_pull_request()
        self.github.add_run(HEAD, "x", conclusion="failure", path=".github/workflows/other.yml")
        self.assertEqual(self.plan("push"), ["secret-scan"])
        self.github.unlisted = 1
        self.assertEqual(self.plan("push"), EVERYTHING)

    def test_another_tree(self):
        self.pass_pull_request()
        moved = sha("moved")
        self.github.commits[PUSHED] = (moved, [BASE, HEAD])
        self.github.trees[moved] = {"README.md": "1", "src/a.ts": "2", "src/b.ts": "3"}
        self.assertEqual(self.plan("push"), EVERYTHING)

    def test_the_head_must_be_the_pushed_commit_or_a_merged_parent(self):
        self.pass_pull_request()
        self.github.commits[PUSHED] = (NEW_TREE, [BASE])  # a squash merge: the head is unknown
        self.assertEqual(self.plan("push"), EVERYTHING)

    def test_every_setting_belongs_to_the_set_of_checks(self):
        changes = {
            "check-commands": "pnpm test", "working-directory": "app", "node-version": "26",
            "runner": '"macos-latest"', "codebuild-project": "p", "codebuild-image": "other", "fetch-depth": 0,
        }
        for name, value in changes.items():
            with self.subTest(name):
                self.setUp()
                self.pass_pull_request()
                self.inputs[name] = value
                self.assertEqual(self.plan("push"), ["checks", "secret-scan"])

    def test_another_version_of_the_shared_workflow(self):
        self.pass_pull_request()
        self.job = {"workflow_sha": "e" * 40}
        self.assertEqual(self.plan("push"), ["checks", "secret-scan"])

    def test_unknown_version_records_and_reuses_nothing(self):
        self.pass_pull_request()
        self.job = {}
        self.assertEqual(self.plan("push"), ["checks", "secret-scan"])
        self.assertEqual(self.outputs["marker"], "Tree not recorded")

    def test_a_workflow_called_by_path_is_covered_by_the_tree(self):
        self.job = {"workflow_sha": MERGE}
        self.pass_pull_request()
        self.job = {"workflow_sha": PUSHED}
        self.assertEqual(self.plan("push"), ["secret-scan"])

    def test_only_a_job_that_succeeded_counts(self):
        for conclusion in ("skipped", "failure", "cancelled", None):
            with self.subTest(conclusion):
                self.setUp()
                self.pass_pull_request(results={"checks": conclusion})
                self.assertEqual(self.plan("push"), ["checks", "secret-scan"])

    def test_a_part_that_the_pull_request_did_not_run(self):
        self.pass_pull_request()
        self.github.runs.pop(0)  # the previous push did not pass, so the push needs every part
        self.assertEqual(self.plan("push"), ["secret-scan", "e2e", "audit"])

    def test_malformed_records(self):
        self.plan("pull_request")
        good = self.outputs["marker"]
        for marker in ("Tree", good + " ", "x " + good, good.replace(NEW_TREE, NEW_TREE[:12]), good.upper(), good + "=", ""):
            with self.subTest(marker):
                self.setUp()
                self.github.add_run(HEAD, marker, results={"checks": "success", "secret-scan": "success"})
                self.assertEqual(self.plan("push"), EVERYTHING)

    def test_two_records_or_an_incomplete_job_list_are_not_trusted(self):
        run = self.pass_pull_request()
        steps = self.github.jobs[run["id"]][0]["steps"]
        steps.append(dict(steps[1]))
        self.assertEqual(self.plan("push"), EVERYTHING)
        steps.pop()
        jobs = self.github.jobs[run["id"]]
        with mock.patch.object(self.github, "get", wraps=self.github.get) as get:
            real = get._mock_wraps
            get.side_effect = lambda path, **q: (
                {"total_count": 101, "jobs": jobs} if path == f"actions/runs/{run['id']}/jobs" else real(path, **q))
            self.assertEqual(self.plan("push"), EVERYTHING)

    def test_a_job_of_another_call_does_not_count(self):
        run = self.pass_pull_request(caller="web / ")
        for job in self.github.jobs[run["id"]][1:]:
            job["name"] = job["name"].replace("web / ", "infra / ")
        self.assertEqual(self.plan("push"), ["checks", "secret-scan"])

    def test_api_failure(self):
        self.pass_pull_request()
        for path in ("actions/runs", f"actions/runs/{self.github.runs[-1]['id']}/jobs", "git/commits"):
            with self.subTest(path):
                self.github.fail = path
                self.assertIn("checks", self.plan("push"))
                self.assertTrue(self.warnings)


class ScheduleTest(PlanTestCase):
    def test_daily_e2e(self):
        self.assertEqual(self.plan("schedule", {"schedule": "0 18 * * *"}), ["e2e"])
        self.assertTrue(self.outputs["e2e-full"])
        self.github.add_run(PUSHED, self.outputs["marker"], event="schedule", head_branch="main")
        self.assertEqual(self.plan("schedule", {"schedule": "0 18 * * *"}), [])

    def test_a_long_quiet_period_does_not_hide_the_run_that_passed(self):
        self.plan("schedule", {"schedule": "0 18 * * *"})
        for night in range(60):
            self.github.add_run(PUSHED, self.outputs["marker"], event="schedule", head_branch="main",
                                results={"e2e": "success" if night == 0 else "skipped"})
        self.assertEqual(self.plan("schedule", {"schedule": "0 18 * * *"}), [])

    def test_the_smaller_e2e_does_not_stand_for_the_full_one(self):
        self.change("apps/web/a.tsx")
        self.pass_pull_request()
        self.assertEqual(self.plan("schedule", {"schedule": "0 18 * * *"}), ["e2e"])

    def test_the_same_commands_do(self):
        self.inputs["e2e-full-commands"] = ""
        self.change("apps/web/a.tsx")
        self.pass_pull_request()
        self.assertEqual(self.plan("schedule", {"schedule": "0 18 * * *"}), [])

    def test_weekly_audit_always_runs(self):
        for _ in range(2):
            self.assertEqual(self.plan("schedule", {"schedule": "0 1 * * 1"}), ["audit"])
            self.github.add_run(PUSHED, self.outputs["marker"], event="schedule", head_branch="main")

    def test_one_cron_for_both(self):
        self.inputs["audit-schedule"] = self.inputs["e2e-schedule"]
        self.assertEqual(self.plan("schedule", {"schedule": "0 18 * * *"}), ["e2e", "audit"])

    def test_another_cron_runs_everything(self):
        self.assertEqual(self.plan("schedule", {"schedule": "9 9 * * *"}), EVERYTHING)


class ConfigurationTest(PlanTestCase):
    def test_optional_parts(self):
        self.inputs.update({"e2e-commands": "", "e2e-full-commands": "", "audit-commands": "", "secret-scan": False})
        self.assertEqual(self.plan("workflow_dispatch"), ["checks"])

    def test_nightly_only_e2e(self):
        self.inputs["e2e-commands"] = ""
        self.change("apps/web/a.tsx")
        self.assertNotIn("e2e", self.plan("pull_request"))
        self.assertIn("e2e", self.plan("schedule", {"schedule": "0 18 * * *"}))

    def test_errors(self):
        for changes in ({"check-commands": " \n"}, {"e2e-paths": "{a}"},
                        {"codebuild-project": "p", "e2e-browsers": "chromium webkit"}):
            with self.subTest(changes), self.assertRaises(plan_checks.ConfigError):
                self.inputs = {**INPUTS, **changes}
                self.plan("pull_request")

    def test_main_writes_every_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            event, output, summary = (Path(tmp) / name for name in ("event", "output", "summary"))
            event.write_text("{}", encoding="utf-8")
            env = {
                "GITHUB_EVENT_PATH": str(event), "GITHUB_OUTPUT": str(output), "GITHUB_STEP_SUMMARY": str(summary),
                "GITHUB_WORKFLOW_REF": f"{REPO}/{WORKFLOW}@refs/pull/1/merge", "GITHUB_EVENT_NAME": "pull_request",
                "GITHUB_SHA": MERGE, "GITHUB_REF_NAME": "1/merge", "GITHUB_REPOSITORY": REPO, "GITHUB_RUN_ID": "1",
                "GH_TOKEN": "x", "JOB_CONTEXT": json.dumps(self.job), "WORKFLOW_INPUTS": json.dumps(self.inputs),
            }
            with mock.patch.dict(os.environ, env, clear=True), \
                    mock.patch.object(plan_checks, "GitHub", lambda *args: self.github), \
                    mock.patch("builtins.print"):
                self.assertEqual(plan_checks.main(), 0)
            written = dict(line.split("=", 1) for line in output.read_text(encoding="utf-8").splitlines())
            self.assertEqual({key: written[key] for key in PARTS + ["product", "infra", "e2e-full"]}, {
                "checks": "true", "build": "false", "secret-scan": "true", "e2e": "false", "audit": "false",
                "product": "true", "infra": "false", "e2e-full": "false"})
            self.assertRegex(written["marker"], plan_checks.MARKER)
            self.assertIn("| E2E | skipped", summary.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
