#!/usr/bin/env python3
"""Upsert a compact status summary (the JSON produced by parse_robot.py /
parse_lychee.py) into the Supabase `status_snapshots` table that the /status
page reads. Replaces the old orphan-branch publisher (publish-status.sh).

Usage: publish_snapshot.py <framework> <file.json>
  e.g. publish_snapshot.py robot status/robot.json
       publish_snapshot.py links status/links.json

The status page is "Supabase-first": besides the result summary, this script
embeds a `run` block (the latest GitHub Actions run's URL, conclusion, commit,
timing) into the published payload, so the page can render each framework's
run card straight from the snapshot — no per-repo GitHub Actions API calls.
That's what lets the test suites live in their own repos: each one publishes a
self-describing row for its framework key. The `run` block is built from the
standard GitHub Actions env vars and the parsed results, so no extra config is
needed; outside CI (no GITHUB_RUN_ID) it's simply omitted.

Connects with the standard libpq env vars (PGHOST/PGUSER/PGPASSWORD/PGPORT/
PGDATABASE/PGSSLMODE) — psycopg.connect() reads them automatically. The table is
created on first use, so no manual seeding is required.
"""
import json
import os
import subprocess
import sys
import time
from datetime import datetime, timedelta

import psycopg
from psycopg.types.json import Jsonb


def _git_subject(sha):
    """Best-effort one-line commit subject for `sha` from the checked-out repo."""
    if not sha:
        return ""
    try:
        out = subprocess.run(
            ["git", "show", "-s", "--format=%s", sha],
            capture_output=True,
            text=True,
            timeout=10,
        )
        return out.stdout.strip() if out.returncode == 0 else ""
    except (OSError, subprocess.SubprocessError):
        return ""


# Conclusions the status page understands (mirrors RunConclusion in
# lib/status/types.ts). An override outside this set is ignored.
VALID_CONCLUSIONS = ("success", "failure", "cancelled", "timed_out", "in_progress", "unknown")


def _derive_conclusion(payload):
    """Map a results payload to a run conclusion the status page understands.

    An explicit STATUS_RUN_CONCLUSION env wins, but only when it's a recognised
    value (an unrecognised one is ignored with a warning rather than written to
    the DB); otherwise it's inferred from the figures: any failed test (robot) or
    broken link (links) is a failure.
    """
    override = os.environ.get("STATUS_RUN_CONCLUSION")
    if override:
        if override in VALID_CONCLUSIONS:
            return override
        print(
            f"warning: ignoring invalid STATUS_RUN_CONCLUSION={override!r} "
            f"(expected one of {', '.join(VALID_CONCLUSIONS)})",
            file=sys.stderr,
        )
    if "failed" in payload:
        return "success" if int(payload.get("failed", 0)) == 0 else "failure"
    if "broken" in payload:
        return "success" if int(payload.get("broken", 0)) == 0 else "failure"
    return "unknown"


def _started_at(generated_at, duration):
    """Approximate run start: when results were produced minus the run duration.

    parse_robot.py records `generatedAt` at the *end* of the run, so subtracting
    the measured duration yields a truer start for the card's "last run · x ago".
    Falls back to the raw produced-time when either input is missing/unparseable.
    """
    if not generated_at or duration is None:
        return generated_at
    try:
        produced = datetime.fromisoformat(generated_at)
        return (produced - timedelta(seconds=int(duration))).isoformat(timespec="seconds")
    except (ValueError, TypeError):
        return generated_at


def build_run(payload):
    """Assemble the `run` block from GitHub Actions env + the parsed payload.

    Returns None when not running inside GitHub Actions (no run to point at), so
    a local publish leaves the snapshot without a run card rather than a broken
    link.
    """
    server = os.environ.get("GITHUB_SERVER_URL")
    repo = os.environ.get("GITHUB_REPOSITORY")
    run_id = os.environ.get("GITHUB_RUN_ID")
    if not (server and repo and run_id):
        return None

    sha = os.environ.get("GITHUB_SHA", "")
    message = os.environ.get("STATUS_RUN_COMMIT_MESSAGE") or _git_subject(sha)

    # Duration: prefer the suite's own measured time (robot.json carries it);
    # otherwise derive the whole-job wall time from STATUS_RUN_STARTED (a unix
    # timestamp a workflow can record at job start — see the link workflow).
    duration = payload.get("durationSec")
    if duration is None:
        started_epoch = os.environ.get("STATUS_RUN_STARTED")
        if started_epoch and started_epoch.isdigit():
            duration = max(0, int(time.time()) - int(started_epoch))

    return {
        "conclusion": _derive_conclusion(payload),
        "runUrl": f"{server}/{repo}/actions/runs/{run_id}",
        "startedAt": _started_at(payload.get("generatedAt"), duration),
        "durationSec": duration,
        "commitSha": sha,
        "commitMessage": message,
    }


def main():
    if len(sys.argv) != 3:
        sys.exit("usage: publish_snapshot.py <framework> <file.json>")
    framework, path = sys.argv[1], sys.argv[2]

    with open(path, encoding="utf-8") as fh:
        payload = json.load(fh)  # validate it parses before touching the DB

    run = build_run(payload)
    if run is not None:
        payload["run"] = run

    # psycopg.connect() with no DSN reads the standard PG* env vars (libpq).
    with psycopg.connect() as conn, conn.cursor() as cur:
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS status_snapshots (
                framework  TEXT PRIMARY KEY,
                payload    JSONB NOT NULL,
                updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
            )
            """
        )
        cur.execute(
            """
            INSERT INTO status_snapshots (framework, payload, updated_at)
            VALUES (%s, %s, now())
            ON CONFLICT (framework)
            DO UPDATE SET payload = EXCLUDED.payload, updated_at = now()
            """,
            # Jsonb adapts to the jsonb column directly; a plain str would bind
            # as text and Postgres won't implicitly cast text -> jsonb.
            (framework, Jsonb(payload)),
        )
        conn.commit()

    print(f"Published '{framework}' snapshot to status_snapshots.")


if __name__ == "__main__":
    main()
