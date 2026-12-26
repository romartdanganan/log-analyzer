"""
Times the C parser against a Python version that gives the same answer.

    make -C parser
    python tools/benchmark.py --mb 200

Both count levels, group errors and count errors per hour. The two reports are compared
first, so this can't time two programs that do different work.
"""

import argparse
import json
import re
import statistics
import subprocess
import tempfile
import time
from collections import Counter
from pathlib import Path

from make_log import lines

PARSER = Path(__file__).resolve().parent.parent / "parser" / "build" / "parser"

LINE = re.compile(r"(\d{4}-\d\d-\d\d \d\d):\S+ (FATAL|ERROR|WARN|INFO|DEBUG) (.*)")
QUOTED = re.compile(r"'[^']*'")
HEX_ID = re.compile(r"\b(?=[0-9a-f]*\d)[0-9a-f]{6,}\b")
NUMBER = re.compile(r"\d+")


def python_version(path):
    """Simpler than the C parser: it only handles the one line format in the test log."""
    total, levels, groups, hours = 0, Counter(), Counter(), Counter()
    with open(path, encoding="utf-8") as log:
        for line in log:
            total += 1
            match = LINE.match(line)
            hour, level, message = match.groups()
            levels[level.lower()] += 1
            if level in ("ERROR", "FATAL"):
                hours[hour + ":00"] += 1
                pattern = NUMBER.sub("#", HEX_ID.sub("#", QUOTED.sub("'*'", message)))
                groups[pattern] += 1
    return total, dict(levels), dict(groups), dict(hours)


def c_version(path):
    output = subprocess.run([PARSER, "--json", path], capture_output=True, check=True).stdout
    report = json.loads(output)
    return (
        report["total_lines"],
        {level: n for level, n in report["levels"].items() if n},
        {group["pattern"]: group["count"] for group in report["groups"]},
        {hour["hour"]: hour["errors"] for hour in report["hours"] if hour["errors"]},
    )


def seconds(function, path, runs):
    times = []
    for _ in range(runs):
        start = time.perf_counter()
        function(path)
        times.append(time.perf_counter() - start)
    return statistics.median(times)


def main():
    options = argparse.ArgumentParser()
    options.add_argument("--mb", type=int, default=200)
    options.add_argument("--runs", type=int, default=5)
    args = options.parse_args()

    with tempfile.NamedTemporaryFile("w", suffix=".log") as log:
        block = "".join(lines(20000, seed=1))
        for _ in range(max(1, args.mb * 1_000_000 // len(block))):
            log.write(block)
        log.flush()
        size = Path(log.name).stat().st_size / 1_000_000

        if c_version(log.name) != python_version(log.name):
            raise SystemExit("The two versions disagree, so the timing would mean nothing.")

        c = seconds(c_version, log.name, args.runs)
        python = seconds(python_version, log.name, args.runs)

    print(f"File: {size:.0f} MB, median of {args.runs} runs")
    print(f"C:      {c:.2f} s  ({size / c:.0f} MB per second)")
    print(f"Python: {python:.2f} s  ({size / python:.0f} MB per second)")
    print(f"C is {python / c:.1f} times faster")


if __name__ == "__main__":
    main()
