# robot-framework-beechbit

Robot Framework test suite for [**beechbit.dev**](https://beechbit.dev) — and a
standalone portfolio piece. It runs HTTP-level smoke checks against the live
site and **publishes its results to the same Supabase database the site's
[`/status`](https://beechbit.dev/status) page reads**, so the Robot Framework
card and test panel there are driven by this repo.

> Staged inside the beechbit app repo under `robot-framework-beechbit/` so
> nothing was lost in the split. Move this folder into its own repository
> (`git init` → push), then delete it from the app repo.

## What's here

```
tests/
  smoke.robot          # site reachability + brand smoke checks
  mobile_smoke.robot   # mobile viewport + hamburger-nav markup checks
scripts/
  parse_robot.py       # output.xml → compact status JSON (lib/status shape)
  publish_snapshot.py  # upsert that JSON (+ a run block) into Supabase
connector/
  postgres_db.py       # robotframework-dashboard custom DB class (history)
  README.md            # connector setup
.github/workflows/
  robot.yml            # run → parse → publish → build & deploy dashboard
requirements.txt
```

## Run locally

```bash
pip install -r requirements.txt
robot --outputdir results tests/          # run the suites
python scripts/parse_robot.py results/output.xml status/robot.json
```

To publish to Supabase locally, copy `.env.example` → `.env`, fill in the
Session-pooler credentials, then:

```bash
set -a; . ./.env; set +a
python scripts/publish_snapshot.py robot status/robot.json
```

## How it feeds beechbit.dev/status

The status page is **Supabase-first**: every framework publishes one row into a
shared `status_snapshots` table, keyed by framework name. `publish_snapshot.py`
writes the parsed results **plus a `run` block** (run URL, conclusion, commit,
timing) built from the GitHub Actions environment — so the page renders this
repo's run card straight from the snapshot, with no cross-repo GitHub API calls.

That's the whole integration contract. Any test repo (Playwright, Cypress, …)
joins the page the same way: publish a row for its framework key. The app side
just lists the framework in `lib/status/fetchStatus.ts` and adds a panel.

## CI setup

Add these repository secrets (**Settings → Secrets and variables → Actions**):

| Secret | Value |
| --- | --- |
| `PGHOST`, `PGUSER`, `PGPASSWORD` | Supabase Session pooler connection info |
| `VERCEL_TOKEN`, `VERCEL_ORG_ID`, `VERCEL_PROJECT_ID` | *(optional)* — to deploy the historical dashboard |

The non-sensitive `PGPORT`/`PGDATABASE`/`PGSSLMODE` are set inline in the
workflow. PR runs validate parsing but never publish. See `connector/README.md`
for the historical dashboard.
