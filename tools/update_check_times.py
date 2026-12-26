"""Refresh tools/check_times.json from a finished `check` run on GitHub Actions.

    python tools/update_check_times.py RUN_ID [RUN_ID ...]   # needs the gh CLI, signed in

Reads every check_all part's log, times each suite from its "=== tests/..." line to the next,
adds the pieces of a split suite back together, keeps the longest time a suite took in the given
runs and writes the suites that took 8 s or more. tools/check_all.py --shard uses the table to
give each CI part about the same amount of work.
"""
import datetime
import json
import re
import subprocess
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPO = "jason-bohan/CircuitBuddy"
MARK = re.compile(r"^(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d+)Z (?:\[(\d+/\d+)\] )?=== (.*)$")


def gh(path):
    return subprocess.run(["gh", "api", path], capture_output=True, text=True, check=True).stdout


def stamp(text):
    return datetime.datetime.fromisoformat(text.split("Z", 1)[0][:26])


def suite_times(log):
    """{suite path: seconds} from one check_all log; pieces of a suite are added together."""
    lines = log.splitlines()
    marks = defaultdict(list)
    for m in filter(None, map(MARK.match, lines)):
        marks[m[2]].append((stamp(m[1]), m[3]))
    if not marks:
        return {}
    end = next(stamp(line) for line in reversed(lines) if line[:4].isdigit())
    times = defaultdict(float)
    for worker in marks.values():
        for (start, name), (stop, _) in zip(worker, worker[1:] + [(end, "")]):
            suite = name.split("::")[0]
            if suite.startswith("tests/") and suite.endswith(".py"):
                times[suite] += (stop - start).total_seconds()
    return times


def main(runs):
    best = defaultdict(float)
    for run in runs:
        jobs = json.loads(gh(f"repos/{REPO}/actions/runs/{run}/jobs?per_page=100"))["jobs"]
        for job in jobs:
            if job["name"].startswith("check_all"):
                for suite, took in suite_times(gh(f"repos/{REPO}/actions/jobs/{job['id']}/logs")).items():
                    best[suite] = max(best[suite], took)
    if not best:
        sys.exit("no check_all suite times found in those runs")
    table = {suite: round(took) for suite, took in sorted(best.items()) if took >= 8}
    (ROOT / "tools/check_times.json").write_text(json.dumps(table, indent=1) + "\n")
    print(f"{len(best)} suites, {sum(best.values()) / 60:.1f} min in all; wrote {len(table)} to tools/check_times.json")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    main(sys.argv[1:])
