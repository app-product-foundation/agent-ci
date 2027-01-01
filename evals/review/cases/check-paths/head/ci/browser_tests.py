"""Print `run` when the change needs the browser tests, otherwise `skip`."""
import fnmatch
import sys
from pathlib import Path

from changed_files import changed_files


def read_patterns(text):
    lines = (line.strip() for line in text.splitlines())
    return [line for line in lines if line and not line.startswith("#")]


def needs_browser_tests(paths, patterns):
    return any(fnmatch.fnmatch(path, pattern) for path in paths for pattern in patterns)


if __name__ == "__main__":
    patterns = read_patterns(Path(__file__).with_name("browser-paths.txt").read_text())
    print("run" if needs_browser_tests(changed_files(*sys.argv[1:3]), patterns) else "skip")
