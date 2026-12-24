"""Tests that .github/workflows/checks.yml keeps what its callers and action/plan-checks rely on.

Run from the repository root: python3 -m unittest discover -s tests
"""
import importlib.util
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TEXT = (ROOT / ".github/workflows/checks.yml").read_text(encoding="utf-8")

spec = importlib.util.spec_from_file_location("plan_checks", ROOT / "action/plan-checks/scripts/plan-checks.py")
plan_checks = importlib.util.module_from_spec(spec)
spec.loader.exec_module(plan_checks)


def blocks(text, indent):
    """Split `text` into {key: block} at the keys with this indent."""
    parts = re.split(rf"^ {{{indent}}}([a-z0-9-]+):\n", text, flags=re.MULTILINE)
    return dict(zip(parts[1::2], parts[2::2]))


JOBS = blocks(TEXT[TEXT.index("\njobs:\n"):], 2)
INPUTS = blocks(TEXT[TEXT.index("    inputs:\n"):TEXT.index("    outputs:\n")], 6)


class ChecksWorkflowTest(unittest.TestCase):
    def test_check_names_are_fixed_and_known_to_the_plan(self):
        names = {key: re.search(r"^    name: (.+)$", job, re.MULTILINE)[1] for key, job in JOBS.items()}
        self.assertEqual(names, {"plan": plan_checks.PLAN_JOB, **plan_checks.JOB_NAMES})

    def test_a_job_is_skipped_only_when_the_plan_says_false(self):
        for part in plan_checks.JOB_NAMES:
            condition = re.search(r"^    if: (.+)$", JOBS[part], re.MULTILINE)[1]
            self.assertIn("!cancelled()", condition)
            self.assertIn(f"needs.plan.outputs.{part} != 'false'", condition)

    def test_the_plan_reads_only_inputs_that_exist(self):
        used = set(plan_checks.PATH_INPUTS.values()).union(*plan_checks.SETTINGS.values())
        used |= set(re.findall(r'inputs\["([a-z0-9-]+)"\]', Path(plan_checks.__file__).read_text(encoding="utf-8")))
        self.assertLessEqual(used, set(INPUTS))

    def test_every_input_of_a_job_is_part_of_its_digest(self):
        # An input that changes what a job checks must be in SETTINGS, or a run with another value
        # would count as the same check. These change only where, when or how fast it runs.
        neutral = {
            "check-instance-size", "e2e-instance-size", "timeout-minutes", "build-cache-path",
            "check-artifact-path", "e2e-report-path", "secret-scan",
            "e2e-commands", "e2e-full-commands",  # in the digest as the commands that were chosen
        }
        for part, settings in plan_checks.SETTINGS.items():
            used = set(re.findall(r"inputs\.([a-z0-9-]+)", JOBS[part])) - neutral
            if part == "secret-scan":
                used -= set(plan_checks.ENVIRONMENT)  # the result depends on the history alone
            self.assertEqual(used, set(settings), part)

    def test_codebuild_timeouts_stay_below_lambdas_limit(self):
        for key, job in JOBS.items():
            timeout = re.search(r"^    timeout-minutes: (.+)$", job, re.MULTILINE)[1]
            if timeout.isdigit():
                self.assertLess(int(timeout), 15, key)
            else:
                self.assertIn(
                    "inputs.codebuild-project != '' && (inputs.timeout-minutes > 0 && inputs.timeout-minutes < 13 "
                    "&& inputs.timeout-minutes || 13)", timeout, key)

    def test_permissions(self):
        self.assertRegex(TEXT, r"(?m)^permissions: \{\}$")
        self.assertNotIn(": write", TEXT)
        self.assertNotIn("secrets.", TEXT)
        for key, job in JOBS.items():
            self.assertEqual("actions: read" in job, key == "plan")
            self.assertEqual(job.count("actions/checkout@"), job.count("persist-credentials: false"))

    def test_caches_are_for_hosted_runners_only(self):
        setup = (ROOT / "action/setup-project/action.yml").read_text(encoding="utf-8")
        self.assertIn("cache: ${{ runner.environment == 'github-hosted' }}", setup)
        for name in ("setup-project", "install-browsers"):
            steps = (ROOT / f"action/{name}/action.yml").read_text(encoding="utf-8").split("\n    - ")
            for step in steps:
                if "actions/cache@" in step:
                    self.assertIn("if: runner.environment == 'github-hosted'", step)


if __name__ == "__main__":
    unittest.main()
