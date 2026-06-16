"""Custom Postgres (Supabase) database class for robotframework-dashboard.

Usage:
    robotdashboard -o output.xml -c postgres_db.py

The class is loaded dynamically by robotdashboard, so it MUST be named exactly
``DatabaseProcessor`` and it MUST NOT use relative imports.

Connection credentials are read from environment variables (a local ``.env`` is
auto-loaded if python-dotenv is installed) so no secrets live in the repo:

    PGHOST       Supabase host (use the Session pooler host, e.g.
                 aws-0-<region>.pooler.supabase.com)
    PGPORT       default 5432 (Session pooler / direct connection)
    PGUSER       e.g. postgres.<project-ref>
    PGPASSWORD   your database password
    PGDATABASE   default "postgres"
    PGSSLMODE    default "require" (Supabase requires SSL)

This is a port of the SQLite implementation shipped with robotframework-dashboard
(targeting v2.1.0), adapted for psycopg (v3) / Postgres. Postgres-specific changes
versus the SQLite reference:

  * DELETE/UPDATE use parameterized queries (``%s``) instead of formatting values
    inside double quotes, because in Postgres double quotes denote identifiers,
    not string literals.
  * Inserted values are coerced (ints for the count columns, ``str`` for the
    rest) to mirror SQLite's TEXT/INTEGER column affinity. Postgres does not
    implicitly cast e.g. a float into a TEXT column.
"""

import os
import re
from pathlib import Path
from datetime import datetime, timezone, timedelta
from typing import Union

import psycopg
from psycopg.rows import dict_row

from robotframework_dashboard.abstractdb import AbstractDatabaseProcessor

try:
    # Optional convenience: load a local .env if python-dotenv is available.
    from dotenv import load_dotenv
except ImportError:  # pragma: no cover - dotenv is optional
    def load_dotenv(*args, **kwargs):
        return False


CREATE_RUNS = """
CREATE TABLE IF NOT EXISTS runs (
    run_start TEXT, full_name TEXT, name TEXT,
    total INTEGER, passed INTEGER, failed INTEGER, skipped INTEGER,
    elapsed_s TEXT, start_time TEXT, tags TEXT, run_alias TEXT, path TEXT,
    metadata TEXT, project_version TEXT, custom_filters TEXT,
    UNIQUE (run_start, full_name)
);
"""
CREATE_SUITES = """
CREATE TABLE IF NOT EXISTS suites (
    run_start TEXT, full_name TEXT, name TEXT,
    total INTEGER, passed INTEGER, failed INTEGER, skipped INTEGER,
    elapsed_s TEXT, start_time TEXT, run_alias TEXT, id TEXT
);
"""
CREATE_TESTS = """
CREATE TABLE IF NOT EXISTS tests (
    run_start TEXT, full_name TEXT, name TEXT,
    passed INTEGER, failed INTEGER, skipped INTEGER,
    elapsed_s TEXT, start_time TEXT, message TEXT, tags TEXT, run_alias TEXT, id TEXT
);
"""
CREATE_KEYWORDS = """
CREATE TABLE IF NOT EXISTS keywords (
    run_start TEXT, name TEXT,
    passed INTEGER, failed INTEGER, skipped INTEGER,
    times_run TEXT, total_time_s TEXT, average_time_s TEXT,
    min_time_s TEXT, max_time_s TEXT, run_alias TEXT, owner TEXT
);
"""

INSERT_INTO_RUNS = """ INSERT INTO runs (run_start, full_name, name, total, passed, failed, skipped, elapsed_s, start_time, tags, run_alias, path, metadata, project_version, custom_filters) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) """
INSERT_INTO_SUITES = """ INSERT INTO suites (run_start, full_name, name, total, passed, failed, skipped, elapsed_s, start_time, run_alias, id) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) """
INSERT_INTO_TESTS = """ INSERT INTO tests (run_start, full_name, name, passed, failed, skipped, elapsed_s, start_time, message, tags, run_alias, id) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) """
INSERT_INTO_KEYWORDS = """ INSERT INTO keywords (run_start, name, passed, failed, skipped, times_run, total_time_s, average_time_s, min_time_s, max_time_s, run_alias, owner) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) """

SELECT_FROM_RUNS = """ SELECT * FROM runs ORDER BY run_start """
SELECT_RUN_STARTS_FROM_RUNS = """ SELECT run_start FROM runs ORDER BY run_start """
SELECT_RUN_DATA = """ SELECT name, run_start, run_alias, tags, custom_filters FROM runs ORDER BY run_start """
SELECT_FROM_SUITES = """ SELECT * FROM suites """
SELECT_FROM_TESTS = """ SELECT * FROM tests """
SELECT_FROM_KEYWORDS = """ SELECT * FROM keywords """

DELETE_FROM_RUNS = """ DELETE FROM runs WHERE run_start = %s """
DELETE_FROM_SUITES = """ DELETE FROM suites WHERE run_start = %s """
DELETE_FROM_TESTS = """ DELETE FROM tests WHERE run_start = %s """
DELETE_FROM_KEYWORDS = """ DELETE FROM keywords WHERE run_start = %s """

UPDATE_RUN_PATH = """ UPDATE runs SET path = %s WHERE run_start = %s """

# Column indexes (in the final inserted tuple) that map to INTEGER columns.
RUNS_INT_COLUMNS = {3, 4, 5, 6}
SUITES_INT_COLUMNS = {3, 4, 5, 6}
TESTS_INT_COLUMNS = {3, 4, 5}
KEYWORDS_INT_COLUMNS = {2, 3, 4}


def _coerce(row, int_columns):
    """Mirror SQLite affinity: ints for count columns, str for the rest, None stays None.

    Postgres will not implicitly cast a numeric value into a TEXT column, so we
    normalize every value to the Python type matching its declared column type.
    """
    coerced = []
    for index, value in enumerate(row):
        if value is None:
            coerced.append(None)
        elif index in int_columns:
            coerced.append(int(value))
        else:
            coerced.append(value if isinstance(value, str) else str(value))
    return tuple(coerced)


class DatabaseProcessor(AbstractDatabaseProcessor):
    def __init__(self, database_path: Path):
        """Load configuration and ensure the tables exist.

        ``database_path`` is part of the interface but unused for Postgres; the
        connection target comes from environment variables instead.
        """
        load_dotenv()
        self.database_path = database_path
        self.connection = None
        # Create tables once up front, then close. robotdashboard calls
        # open_database() again before doing any real work.
        self.open_database()
        self._create_tables()
        self.close_database()

    def open_database(self):
        """Open the connection to the Supabase Postgres database."""
        missing = [v for v in ("PGHOST", "PGUSER", "PGPASSWORD") if not os.environ.get(v)]
        if missing:
            raise RuntimeError(
                f"Missing required environment variable(s): {', '.join(missing)}. "
                "Copy .env.example to .env and fill in your Supabase credentials."
            )
        self.connection = psycopg.connect(
            host=os.environ["PGHOST"],
            port=os.environ.get("PGPORT", "5432"),
            user=os.environ["PGUSER"],
            password=os.environ["PGPASSWORD"],
            dbname=os.environ.get("PGDATABASE", "postgres"),
            sslmode=os.environ.get("PGSSLMODE", "require"),
            # None disables server-side prepared statements, keeping the class
            # working even via Supabase's transaction pooler (port 6543).
            prepare_threshold=None,
            row_factory=dict_row,
        )

    def close_database(self):
        """Close the connection to the database."""
        if self.connection is not None:
            self.connection.close()
            self.connection = None

    def _create_tables(self):
        """Create the four tables if they do not already exist (idempotent)."""
        with self.connection.cursor() as cursor:
            cursor.execute(CREATE_RUNS)
            cursor.execute(CREATE_SUITES)
            cursor.execute(CREATE_TESTS)
            cursor.execute(CREATE_KEYWORDS)
        self.connection.commit()

    def run_start_exists(self, run_start: str):
        """Return True if a run with this run_start is already stored."""
        with self.connection.cursor() as cursor:
            run_rows = cursor.execute(SELECT_RUN_STARTS_FROM_RUNS).fetchall()
        run_starts = [row["run_start"] for row in run_rows]
        # Use startswith to handle TZ-aware run_starts in the DB (e.g.
        # "2025-03-13 00:21:34.123456+02:00") when the incoming run_start has no
        # timezone suffix (e.g. "2025-03-13 00:21:34.123456").
        run_start_str = str(run_start)
        return any(rs == run_start_str or rs.startswith(run_start_str) for rs in run_starts)

    def insert_output_data(
        self,
        output_data: dict,
        tags: list,
        run_alias: str,
        path: Union[Path, str],
        project_version: str,
        custom_filters: str = "",
        timezone: str = "",
    ):
        """Insert all data of an output file into the database."""
        try:
            self._insert_runs(
                output_data["runs"], tags, run_alias, path, project_version, custom_filters, timezone
            )
            self._insert_suites(output_data["suites"], run_alias, timezone)
            self._insert_tests(output_data["tests"], run_alias, timezone)
            self._insert_keywords(output_data["keywords"], run_alias, timezone)
        except Exception as error:
            # A failed statement aborts the Postgres transaction; clear it so the
            # connection stays usable for subsequent operations.
            self.connection.rollback()
            print(f"   ERROR: something went wrong with the database: {error}")

    def _insert_runs(
        self, runs: list, tags: list, run_alias: str, path: Union[Path, str],
        project_version, custom_filters, timezone,
    ):
        full_runs = []
        for run in runs:
            *rest, metadata = run
            # Append timezone offset to run_start (first element)
            run_start_with_tz = f"{rest[0]}{timezone}" if timezone else str(rest[0])
            new_run = (
                run_start_with_tz,
                *rest[1:],
                ",".join(tags),
                run_alias,
                str(path),
                metadata,
                project_version,
                custom_filters,
            )
            full_runs.append(_coerce(new_run, RUNS_INT_COLUMNS))
        with self.connection.cursor() as cursor:
            cursor.executemany(INSERT_INTO_RUNS, full_runs)
        self.connection.commit()

    def _insert_suites(self, suites: list, run_alias: str, timezone: str = ""):
        full_suites = []
        for suite in suites:
            suite = list(suite)
            if timezone:
                suite[0] = f"{suite[0]}{timezone}"
            suite.insert(9, run_alias)
            full_suites.append(_coerce(suite, SUITES_INT_COLUMNS))
        with self.connection.cursor() as cursor:
            cursor.executemany(INSERT_INTO_SUITES, full_suites)
        self.connection.commit()

    def _insert_tests(self, tests: list, run_alias: str, timezone: str = ""):
        full_tests = []
        for test in tests:
            test = list(test)
            if timezone:
                test[0] = f"{test[0]}{timezone}"
            test.insert(10, run_alias)
            full_tests.append(_coerce(test, TESTS_INT_COLUMNS))
        with self.connection.cursor() as cursor:
            cursor.executemany(INSERT_INTO_TESTS, full_tests)
        self.connection.commit()

    def _insert_keywords(self, keywords: list, run_alias: str, timezone: str = ""):
        full_keywords = []
        for keyword in keywords:
            keyword = list(keyword)
            if timezone:
                keyword[0] = f"{keyword[0]}{timezone}"
            keyword.insert(10, run_alias)
            full_keywords.append(_coerce(keyword, KEYWORDS_INT_COLUMNS))
        with self.connection.cursor() as cursor:
            cursor.executemany(INSERT_INTO_KEYWORDS, full_keywords)
        self.connection.commit()

    @staticmethod
    def _get_local_timezone_offset():
        """Return the local machine's timezone offset as a string like +01:00."""
        now = datetime.now(timezone.utc).astimezone()
        offset = now.utcoffset()
        total_seconds = int(offset.total_seconds())
        sign = "+" if total_seconds >= 0 else "-"
        hours, remainder = divmod(abs(total_seconds), 3600)
        minutes = remainder // 60
        return f"{sign}{hours:02d}:{minutes:02d}"

    @staticmethod
    def _has_timezone_offset(run_start: str):
        """Return True if run_start ends with a timezone offset like +02:00 / -05:00."""
        if len(run_start) < 6:
            return False
        suffix = run_start[-6:]
        return (
            suffix[0] in ("+", "-")
            and suffix[3] == ":"
            and suffix[1:3].isdigit()
            and suffix[4:6].isdigit()
        )

    def get_data(self):
        """Return all stored data as {"runs", "suites", "tests", "keywords"}."""
        data, runs, suites, tests, keywords, aliases = {}, [], [], [], [], {}
        name_labels = {}
        local_tz = self._get_local_timezone_offset()
        alias_counter = 1
        run_name_counter = 1
        cursor = self.connection.cursor()
        # Runs
        for run_row in cursor.execute(SELECT_FROM_RUNS).fetchall():
            row = dict(run_row)
            # exception made for versions before 0.6.0 without run_aliases
            if row["run_alias"] is None or row["run_alias"] == "":
                alias = f"Alias {alias_counter}"
                aliases[row["run_start"]] = alias
                row["run_alias"] = alias
                alias_counter += 1
            else:
                if row["run_alias"] in aliases.values():
                    alias = f"{row['run_alias']} {alias_counter}"
                    aliases[row["run_start"]] = alias
                    row["run_alias"] = alias
                    alias_counter += 1
                else:
                    aliases[row["run_start"]] = row["run_alias"]
            # Build a deduplicated run_name for display
            run_name = row["name"] or ""
            if run_name in name_labels.values():
                dedup_name = f"{run_name} {run_name_counter}"
                name_labels[row["run_start"]] = dedup_name
                row["run_name"] = dedup_name
                run_name_counter += 1
            else:
                name_labels[row["run_start"]] = run_name
                row["run_name"] = run_name
            # exception made for versions before 0.8.1 without path
            if row["path"] is None:
                row["path"] = ""
            # For older entries without timezone in run_start, append local timezone
            if not self._has_timezone_offset(row["run_start"]):
                row["run_start"] = f"{row['run_start']}{local_tz}"
            runs.append(row)
        data["runs"] = runs
        # Prefix lookups (first 19 chars) for edge cases
        alias_prefix_lookup = {key[:19]: alias for key, alias in aliases.items()}
        name_prefix_lookup = {key[:19]: name for key, name in name_labels.items()}

        def attach(row):
            if not self._has_timezone_offset(row["run_start"]):
                row["run_start"] = f"{row['run_start']}{local_tz}"
            run_start = row["run_start"]
            row["run_alias"] = aliases.get(run_start, alias_prefix_lookup.get(run_start[:19], ""))
            row["run_name"] = name_labels.get(run_start, name_prefix_lookup.get(run_start[:19], ""))
            return row

        # Suites
        for suite_row in cursor.execute(SELECT_FROM_SUITES).fetchall():
            row = dict(suite_row)
            if row["id"] is None:
                row["id"] = ""
            suites.append(attach(row))
        data["suites"] = suites
        # Tests
        for test_row in cursor.execute(SELECT_FROM_TESTS).fetchall():
            row = dict(test_row)
            if row["tags"] is None:
                row["tags"] = ""
            if row["id"] is None:
                row["id"] = ""
            tests.append(attach(row))
        data["tests"] = tests
        # Keywords
        for keyword_row in cursor.execute(SELECT_FROM_KEYWORDS).fetchall():
            keywords.append(attach(dict(keyword_row)))
        data["keywords"] = keywords
        cursor.close()
        return data

    def _get_runs(self):
        """Return (run_starts, names, aliases, tags, custom_filters) ordered oldest-first."""
        with self.connection.cursor() as cursor:
            data = cursor.execute(SELECT_RUN_DATA).fetchall()
        runs, names, aliases, tags, custom_filters = [], [], [], [], []
        for entry in data:
            runs.append(entry["run_start"])
            names.append(entry["name"])
            aliases.append(entry["run_alias"])
            tags.append(entry["tags"])
            custom_filters.append(entry.get("custom_filters") or "")
        return runs, names, aliases, tags, custom_filters

    def _get_run_paths(self) -> dict:
        """Return a dict mapping run_start -> path for all runs."""
        with self.connection.cursor() as cursor:
            data = cursor.execute(SELECT_FROM_RUNS).fetchall()
        return {entry["run_start"]: (entry.get("path") or "") for entry in data}

    def list_runs(self):
        """Print all available runs to the console."""
        run_starts, run_names, run_aliases, run_tags, _ = self._get_runs()
        for index, run_start in enumerate(run_starts):
            print(f"  Run {str(index).ljust(3, ' ')} | {run_start} | {run_names[index]}")
        if len(run_starts) == 0:
            print("  WARNING: There are no runs so the dashboard will be empty!")

    def remove_runs(self, remove_runs: list):
        """Remove the provided runs and all their corresponding data."""
        run_starts, run_names, run_aliases, run_tags, _ = self._get_runs()
        console = ""
        for run in remove_runs:
            try:
                if "run_start=" in run:
                    console += self._remove_by_run_start(run, run_starts)
                elif "index=" in run:
                    console += self._remove_by_index(run, run_starts)
                elif "alias=" in run:
                    console += self._remove_by_alias(run, run_starts, run_aliases)
                elif "tag=" in run:
                    console += self._remove_by_tag(run, run_starts, run_tags)
                elif "limit=" in run:
                    console += self._remove_by_limit(run, run_starts)
                elif "age=" in run:
                    console += self._remove_by_age(run, run_starts)
                else:
                    message = (
                        f"  ERROR: incorrect usage of the remove_run feature ({run}), "
                        "check out robotdashboard --help for instructions"
                    )
                    print(message)
                    console += message + "\n"
            except Exception:
                message = (
                    f"  ERROR: Could not find run to remove from the database: {run}, "
                    "check out robotdashboard --help for instructions"
                )
                print(message)
                console += message + "\n"
        return console

    def _remove_by_run_start(self, run: str, run_starts: list):
        run_start = run.replace("run_start=", "")
        if run_start not in run_starts:
            message = f"  ERROR: Could not find run to remove from the database: run_start={run_start}"
            print(message)
            return message + "\n"
        self._remove_run(run_start)
        message = f"  Removed run from the database: run_start={run_start}"
        print(message)
        return message + "\n"

    def _remove_by_index(self, run: str, run_starts: list):
        console = ""
        items = run.replace("index=", "").split(";")
        indexes = []
        for item in items:
            if ":" in item:
                start, stop = item.split(":")
                for i in range(int(start), int(stop) + 1):
                    indexes.append(i)
            else:
                indexes.append(int(item))
        for index in indexes:
            self._remove_run(run_starts[index])
            message = f"  Removed run from the database: index={index}, run_start={run_starts[index]}"
            print(message)
            console += message + "\n"
        return console

    def _remove_by_alias(self, run: str, run_starts: list, run_aliases: list):
        alias = run.replace("alias=", "")
        run_start = run_starts[run_aliases.index(alias)]
        self._remove_run(run_start)
        message = f"  Removed run from the database: alias={alias}, run_start={run_start}"
        print(message)
        return message + "\n"

    def _remove_by_tag(self, run: str, run_starts: list, run_tags: list):
        console = ""
        tag = run.replace("tag=", "")
        removed = 0
        for index, run_tag in enumerate(run_tags):
            if run_tag and tag in run_tag:
                self._remove_run(run_starts[index])
                message = f"  Removed run from the database: tag={tag}, run_start={run_starts[index]}"
                print(message)
                console += message + "\n"
                removed += 1
        if removed == 0:
            message = f"  WARNING: no runs were removed as no runs were found with tag: {tag}"
            print(message)
            console += message + "\n"
        return console

    def _remove_by_limit(self, run: str, run_starts: list):
        console = ""
        limit = int(run.replace("limit=", ""))
        if limit >= len(run_starts):
            message = (
                f"  WARNING: no runs were removed as the provided limit ({limit}) is higher "
                f"than the total number of runs ({len(run_starts)})"
            )
            print(message)
            return message + "\n"
        for index in range(len(run_starts) - limit):
            self._remove_run(run_starts[index])
            message = f"  Removed run from the database: index={index}, run_start={run_starts[index]}"
            print(message)
            console += message + "\n"
        return console

    def _remove_by_age(self, run_query: str, run_starts: list):
        console = ""
        try:
            clean_query = run_query.replace("age=", "")
            mod, delta = self.parse_time_range(clean_query)
        except ValueError as error:
            return f" ERROR: {error}"
        cutoff = datetime.now(timezone.utc) - delta
        targets = []
        for run_start in run_starts:
            try:
                run_dt = datetime.fromisoformat(run_start)
                if run_dt.tzinfo is None:
                    run_dt = run_dt.replace(tzinfo=timezone.utc)
                if mod == "+" and run_dt < cutoff:
                    targets.append(run_start)
                elif mod == "-" and run_dt > cutoff:
                    targets.append(run_start)
            except ValueError as error:
                print(f"    WARNING: Skipping invalid timestamp: '{run_start}' ({error})")
        if not targets:
            return console + f"  WARNING: no runs were removed as no runs were within range {clean_query}"
        for run_to_remove in targets:
            self._remove_run(run_to_remove)
            message = f"  Removed run from the database: run_start={run_to_remove}"
            print(message)
            console += message + "\n"
        return console

    def parse_time_range(self, range_str: str):
        # Regex groups: [modifier] [value] [unit], e.g., +10d, -4h, 1y
        match = re.fullmatch(r"([+-])?(\d+)([smhdy])", range_str)
        if not match:
            raise ValueError("Invalid format. Use e.g., 10d, +5h, -1y")
        modifier, value, unit = match.groups()
        value = int(value)
        units = {"s": "seconds", "m": "minutes", "h": "hours", "d": "days", "y": "days"}
        # assume a year is 365 days
        delta_kwargs = {units[unit]: value * (365 if unit == "y" else 1)}
        return modifier or "+", timedelta(**delta_kwargs)

    def _remove_run(self, run_start: str):
        """Remove the data of a single run from all tables."""
        with self.connection.cursor() as cursor:
            cursor.execute(DELETE_FROM_RUNS, (run_start,))
            cursor.execute(DELETE_FROM_SUITES, (run_start,))
            cursor.execute(DELETE_FROM_TESTS, (run_start,))
            cursor.execute(DELETE_FROM_KEYWORDS, (run_start,))
        self.connection.commit()

    def vacuum_database(self):
        """No-op: Postgres reclaims space automatically via autovacuum.

        (Manual VACUUM cannot run inside a transaction and is unnecessary here.)
        """
        return ""

    def update_output_path(self, log_path: str):
        """Update a stored output path with the log path (used by the server)."""
        console = ""
        log_name = Path(log_path).name
        output_name = log_name.replace("log", "output").replace(".html", ".xml")
        with self.connection.cursor() as cursor:
            data = cursor.execute(SELECT_FROM_RUNS).fetchall()
            for entry in data:
                path = entry["path"] or ""
                if output_name in path or log_name in path:
                    cursor.execute(UPDATE_RUN_PATH, (log_path, entry["run_start"]))
                    self.connection.commit()
                    console = f"Executed update for run_start={entry['run_start']}\n"
                    break
        if console == "":
            console = (
                f"ERROR: There was no output with the name {output_name} or {log_name} "
                "in any of the existing outputs in the database!\n"
            )
        return console
