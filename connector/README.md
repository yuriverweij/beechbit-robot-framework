# dashboard_postgres_connector

A custom database class that lets
[robotframework-dashboard](https://github.com/MarketSquare/robotframework-dashboard)
store Robot Framework results in **Postgres (Supabase)** instead of a local
SQLite file. This keeps the results database out of the repo and lets reports
accumulate over time in one central place — no `.db` file to commit and
overwrite on every run.

It implements rfdashboard's
[custom database class](https://marketsquare.github.io/robotframework-dashboard/custom-database-class.html)
interface (`AbstractDatabaseProcessor`) as [`postgres_db.py`](./postgres_db.py),
ported from the canonical SQLite implementation and adapted for
[psycopg (v3)](https://www.psycopg.org/psycopg3/).

> **How it's used in this repo:** CI (`.github/workflows/robot.yml`) runs the
> Robot tests once, then processes the results into Supabase through this class
> and deploys the generated `dashboard.html` to a dedicated Vercel project. See
> the [root README](../README.md#historical-test-dashboard) for the full CI /
> deployment story and the one-time Supabase + Vercel provisioning steps. This
> file documents the connector itself and how to run it locally.

## Requirements

- Python 3.9+
- A Supabase project (or any Postgres database)

Dependencies are declared in the repo's root
[`pyproject.toml`](../pyproject.toml) and installed with [uv](https://docs.astral.sh/uv/):

```bash
uv sync
```

## Configure credentials

Copy the template and fill in your Supabase values:

```bash
cp .env.example .env
```

Get the values from the Supabase dashboard under
**Project Settings → Database → Connection string → Session pooler**:

| Variable     | Example                                   |
|--------------|-------------------------------------------|
| `PGHOST`     | `aws-0-<region>.pooler.supabase.com`      |
| `PGPORT`     | `5432`                                    |
| `PGUSER`     | `postgres.<project-ref>`                  |
| `PGPASSWORD` | your database password                    |
| `PGDATABASE` | `postgres`                                |
| `PGSSLMODE`  | `require`                                 |

The `.env` file is gitignored so secrets never reach the repo. (If
`python-dotenv` is not installed, set these as real environment variables
instead — they use the standard libpq names.)

> **Why the Session pooler (port 5432)?** It is IPv4-compatible and supports
> prepared statements. The connector also sets `prepare_threshold=None`, so it
> still works if you point it at the Transaction pooler (port 6543).

The four tables (`runs`, `suites`, `tests`, `keywords`) are created
automatically on first use.

## Local usage

Generate a Robot Framework `output.xml`, then point `robotdashboard` at this
class with `-c`:

```bash
# Process an output.xml into Supabase and generate dashboard.html
robotdashboard -o output.xml -c postgres_db.py

# List the runs currently stored
robotdashboard -c postgres_db.py -d list

# Generate the dashboard from whatever is already in Supabase (no new output)
robotdashboard -c postgres_db.py

# Remove old runs, e.g. keep only the 20 most recent
robotdashboard -c postgres_db.py -r limit=20
```

## Notes

- The class is loaded dynamically by name, so it must stay named
  `DatabaseProcessor` and avoid relative imports.
- `vacuum_database` is a no-op (Postgres autovacuum handles reclamation).
- `_ref/` (if present) holds upstream reference implementations used while
  porting; it is gitignored and not part of the deliverable.
