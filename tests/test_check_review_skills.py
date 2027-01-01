"""Tests for scripts/check-review-skills.py."""
import contextlib
import datetime
import importlib.util
import io
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SPEC = importlib.util.spec_from_file_location("check_review_skills", ROOT / "scripts/check-review-skills.py")
check = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(check)


class CheckReviewSkillsTest(unittest.TestCase):
    def run_check(self, text, today):
        with contextlib.redirect_stdout(io.StringIO()):
            return check.main(text, datetime.date.fromisoformat(today))

    def test_the_newest_entry_counts_wherever_it_stands(self):
        text = "### 2027-01-01\n\n### 2027-02-01\n\n### 2026-12-01\n"
        self.assertEqual(self.run_check(text, "2027-03-04"), 0)
        self.assertEqual(self.run_check(text, "2027-03-05"), 1)

    def test_a_record_without_a_date_is_an_error(self):
        self.assertEqual(self.run_check("## Decisions\n", "2027-01-01"), 2)

    def test_a_date_in_the_future_is_an_error(self):
        self.assertEqual(self.run_check("### 2027-12-01\n", "2027-02-01"), 2)

    def test_the_real_record_has_a_date(self):
        text = check.RECORD.read_text(encoding="utf-8")
        newest = max(check.re.findall(r"^### (\d{4}-\d{2}-\d{2})$", text, check.re.M))
        self.assertEqual(self.run_check(None, newest), 0)


if __name__ == "__main__":
    unittest.main()
