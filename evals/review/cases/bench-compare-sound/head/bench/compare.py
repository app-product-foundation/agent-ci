"""Compare the response times of several builds of the API.

    python bench/compare.py --target old=https://old.example.com@4f1c2aa \
        --target new=https://new.example.com@9be07d3 --output result.json

A target is name=url@build. The build is the commit that must answer, so that a deploy during the run is noticed.
Each scenario runs REQUESTS times against each target. The first WARMUP requests of a scenario fill the caches
and do not count.
"""
import argparse
import concurrent.futures
import json
import statistics
import sys
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path

SCENARIOS = Path(__file__).with_name("scenarios.json")
REQUESTS = 200
WARMUP = 10
TIMEOUT = 10


class BenchError(Exception):
    pass


@dataclass(frozen=True)
class Target:
    name: str
    url: str
    build: str


@dataclass(frozen=True)
class Scenario:
    name: str
    path: str
    body: "dict | None"


@dataclass(frozen=True)
class Sample:
    target: str
    scenario: str
    number: int
    milliseconds: float
    error: "str | None" = None


def parse_target(text):
    name, separator, rest = text.partition("=")
    url, at, build = rest.rpartition("@")
    if not (separator and at and name and url and build):
        raise argparse.ArgumentTypeError(f"not name=url@build: {text}")
    return Target(name, url.rstrip("/"), build)


def load_scenarios(path=SCENARIOS):
    scenarios = []
    for item in json.loads(path.read_text(encoding="utf-8")):
        if not item["path"].startswith("/"):
            raise BenchError(f"{item['name']}: the path must start with /")
        scenarios.append(Scenario(item["name"], item["path"], item.get("body")))
    if not scenarios:
        raise BenchError("no scenarios")
    return scenarios


def send(target, scenario):
    """One request. Returns the build that answered."""
    data = json.dumps(scenario.body).encode() if scenario.body is not None else None
    request = urllib.request.Request(target.url + scenario.path, data=data, headers={
        "Accept": "application/json", "Content-Type": "application/json", "User-Agent": "bench"})
    with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
        response.read()
        return response.headers.get("X-Build")


def measure(target, scenario, number):
    started = time.perf_counter()
    try:
        build = send(target, scenario)
    except Exception as error:
        return Sample(target.name, scenario.name, number, 0, f"{type(error).__name__}: {error}")
    milliseconds = (time.perf_counter() - started) * 1000
    if build != target.build:
        return Sample(target.name, scenario.name, number, 0, f"build {build} answered, not {target.build}")
    return Sample(target.name, scenario.name, number, milliseconds)


def run_scenario(target, scenario, jobs):
    def measure_all(numbers):
        with concurrent.futures.ThreadPoolExecutor(jobs) as pool:
            return list(pool.map(lambda number: measure(target, scenario, number), numbers))

    measure_all(range(WARMUP))
    return measure_all(range(WARMUP, REQUESTS))


def run(targets, scenarios, jobs, save):
    """One scenario and target at a time, so that they do not slow each other down."""
    samples = []
    for scenario in scenarios:
        for target in targets:
            print(f"{scenario.name}: {target.name}", file=sys.stderr)
            samples += run_scenario(target, scenario, jobs)
            save(samples)
    return samples


def percentile(values, percent):
    """The nearest-rank percentile of a list that is not empty."""
    ordered = sorted(values)
    rank = -(-len(ordered) * percent // 100)
    return ordered[max(rank, 1) - 1]


def summarize(targets, scenarios, samples):
    rows = []
    for scenario in scenarios:
        for target in targets:
            mine = [s for s in samples if s.target == target.name and s.scenario == scenario.name]
            times = [s.milliseconds for s in mine if s.error is None]
            rows.append({
                "scenario": scenario.name,
                "target": target.name,
                "failed": len(mine) - len(times),
                "median": statistics.median(times) if times else None,
                "p95": percentile(times, 95) if times else None,
            })
    return rows


def number(value):
    return "-" if value is None else f"{value:.0f}"


def table(rows):
    lines = ["| Scenario | Target | Median (ms) | p95 (ms) | Failed |", "|---|---|---|---|---|"]
    for row in rows:
        lines.append(f"| {row['scenario']} | {row['target']} | {number(row['median'])} | {number(row['p95'])} "
                     f"| {row['failed']} |")
    return "\n".join(lines)


def fastest(targets, rows):
    """The target with the lowest mean of its p95 values, or None when a request failed anywhere."""
    if any(row["failed"] for row in rows):
        return None
    return min((target.name for target in targets), key=lambda name: statistics.mean(
        row["p95"] for row in rows if row["target"] == name))


def main(argv=None):
    parser = argparse.ArgumentParser(description="Compare the response times of several builds of the API.")
    parser.add_argument("--target", type=parse_target, action="append", required=True)
    parser.add_argument("--jobs", type=int, default=4, help="requests at the same time")
    parser.add_argument("--output", type=Path, required=True, help="write every sample to this JSON file")
    args = parser.parse_args(argv)
    if len({target.name for target in args.target}) != len(args.target):
        parser.error("two targets have the same name")
    if args.jobs < 1:
        parser.error("--jobs must be at least 1")
    try:
        scenarios = load_scenarios()
    except (BenchError, OSError, ValueError, KeyError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    for target in args.target:
        for scenario in scenarios:
            problem = measure(target, scenario, 0).error
            if problem:
                print(f"error: {target.name}, {scenario.name}: {problem}", file=sys.stderr)
                return 2

    def save(samples):
        """After each step, so that an interrupted run keeps what it has."""
        text = json.dumps({"builds": {target.name: target.build for target in args.target},
                           "samples": [vars(sample) for sample in samples]}, indent=2)
        partial = args.output.with_name(args.output.name + ".partial")
        partial.write_text(text, encoding="utf-8")
        partial.replace(args.output)

    if args.output.exists():
        print(f"error: {args.output} exists", file=sys.stderr)
        return 2
    try:
        save([])
    except OSError as error:
        print(f"error: cannot write {args.output}: {error.strerror}", file=sys.stderr)
        return 2
    samples = run(args.target, scenarios, args.jobs, save)
    rows = summarize(args.target, scenarios, samples)
    print(table(rows))
    winner = fastest(args.target, rows)
    print(f"\nFastest: {winner}" if winner else "\nNo fastest target, because requests failed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
