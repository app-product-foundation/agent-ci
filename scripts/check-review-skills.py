#!/usr/bin/env python3
"""Fail when the monthly review of the review skills is due. See docs/review-skills.md.

Exit codes: 0 done within MAX_DAYS, 1 due, 2 no dated entry or one in the future.
"""
import datetime
import re
import sys
from pathlib import Path

RECORD = Path(__file__).resolve().parent.parent / "docs" / "review-skills.md"
MAX_DAYS = 31


def main(text=None, today=None):
    text = RECORD.read_text(encoding="utf-8") if text is None else text
    today = today or datetime.datetime.now(datetime.timezone.utc).date()
    dates = [datetime.date.fromisoformat(day) for day in re.findall(r"^### (\d{4}-\d{2}-\d{2})$", text, re.M)]
    if not dates:
        print("::error title=Review skills::docs/review-skills.md has no dated decision")
        return 2
    days = (today - max(dates)).days
    if days < 0:
        print(f"::error title=Review skills::docs/review-skills.md has an entry in the future: {max(dates)}")
        return 2
    if days > MAX_DAYS:
        print(f"::error title=Review skills::The last monthly review was {days} days ago. See docs/review-skills.md")
        return 1
    print(f"The last monthly review was {days} days ago.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
