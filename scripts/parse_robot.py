#!/usr/bin/env python3
"""Parse a Robot Framework output.xml into the compact TestResults JSON the
status page consumes (see lib/status/types.ts).

Usage: parse_robot.py <output.xml> <out.json>

Uses robot.api.ExecutionResult (ships with robotframework — no extra dep).
"""
import json
import os
import sys
from datetime import datetime, timezone

from robot.api import ExecutionResult


def count_suite(suite):
    """Recursively count passed/failed tests in a suite subtree."""
    passed = failed = 0
    for test in suite.tests:
        if test.status == "PASS":
            passed += 1
        elif test.status == "FAIL":
            failed += 1
    for child in suite.suites:
        p, f = count_suite(child)
        passed += p
        failed += f
    return passed, failed


def main():
    if len(sys.argv) != 3:
        sys.exit("usage: parse_robot.py <output.xml> <out.json>")
    in_path, out_path = sys.argv[1], sys.argv[2]

    result = ExecutionResult(in_path)
    total = result.statistics.total

    # Top-level suites: the children of the root suite, or the root itself when
    # a single suite file was executed.
    top = result.suite.suites or [result.suite]
    suites = []
    for s in top:
        p, f = count_suite(s)
        suites.append({"name": s.name, "passed": p, "failed": f})

    payload = {
        "framework": "robot",
        "total": total.passed + total.failed + total.skipped,
        "passed": total.passed,
        "failed": total.failed,
        "skipped": total.skipped,
        "durationSec": round(result.suite.elapsedtime / 1000),
        "generatedAt": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "suites": suites,
    }

    os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, indent=2)
    print(f"Wrote {out_path}: {payload['passed']}/{payload['total']} passed")


if __name__ == "__main__":
    main()
