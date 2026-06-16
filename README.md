# robot-framework-beechbit

Robot Framework test suite for [**beechbit.dev**](https://beechbit.dev) — and a
standalone portfolio piece. It runs browser-level smoke checks against the live
site and **publishes its results to the same Supabase database the site's
[`/status`](https://beechbit.dev/status) page reads**, so the Robot Framework
card and test panel there are driven by this repo.

Built on [uv](https://docs.astral.sh/uv/) + [RobotCode](https://robotcode.io)
with the [Browser library](https://marketplace.robotframework.org/keywords/Browser)
(Playwright). The only thing you install by hand is **uv** — Python, Node.js, and
the Playwright browsers are all managed for you.

---

## Prerequisites

Only one thing needs to be installed manually: **uv**.
Everything else (Python, Node.js, Playwright browsers) is managed by uv or the
Browser library.

### Install uv

**Linux / macOS**
```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
```

**Windows (PowerShell)**
```powershell
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
```

Restart your terminal after installation so `uv` is on your PATH.

> **Note:** uv will automatically download the correct Python version based on
> `pyproject.toml`. No separate Python installation required.

---

## First-time setup

```bash
# Install Python dependencies into .venv
uv sync

# Download Playwright browser binaries
# robotframework-browser[bb] includes Node via browserbatteries — no system Node needed
uv run rfbrowser install
```

---

## Running tests

The `dev` profile is the default (set via `default-profiles` in `robot.toml`),
so locally you rarely need to specify a profile:

| Command | Description |
|---|---|
| `uv run robotcode run` | Headed (browser visible) — uses default `dev` profile |
| `uv run robotcode --profile ci run` | Headless — same as CI pipeline |
| `uv run robotcode run tests/smoketest.robot` | Run a single suite |
| `uv run robotcode run --include smoke` | Run by tag |

### Personal local overrides — `.robot.toml`

For machine-specific settings that shouldn't be shared with the team, create a
`.robot.toml` in the project root (it's gitignored). RobotCode merges config
files in order, with later files winning:

```
robot.toml  →  .robot.toml  →  CLI flags
```

Example `.robot.toml` use cases:

```toml
# Point at a local environment
[variables]
BASE_URL = "https://localhost:8080"

# Change which profile is active by default on your machine
default-profiles = "ci"

# Add tags to run only work-in-progress tests locally
[profiles.dev]
extend-includes = ["wip"]
```

See the included `.robot.toml.example` file for a commented template.

### Viewing results

After a test run, open `results/log.html` in your browser, or use the VS Code
task: `Terminal → Run Task → Open results`.

---

## How it feeds beechbit.dev/status

The status page is **Supabase-first**: every framework publishes one row into a
shared `status_snapshots` table, keyed by framework name. After a run, the
results are parsed and published:

```bash
# Parse output.xml → compact status JSON (lib/status shape)
python scripts/parse_robot.py results/output.xml status/robot.json

# Upsert that JSON (+ a run block) into Supabase
python scripts/publish_snapshot.py robot status/robot.json
```

`publish_snapshot.py` writes the parsed results **plus a `run` block** (run URL,
conclusion, commit, timing) built from the GitHub Actions environment — so the
page renders this repo's run card straight from the snapshot, with no cross-repo
GitHub API calls.

To publish to Supabase locally, copy `.env.example` → `.env`, fill in the
Session-pooler credentials, then:

```bash
set -a; . ./.env; set +a
python scripts/publish_snapshot.py robot status/robot.json
```

That's the whole integration contract. Any test repo (Playwright, Cypress, …)
joins the page the same way: publish a row for its framework key. The app side
just lists the framework in `lib/status/fetchStatus.ts` and adds a panel.

---

## VS Code setup

Open the project folder in VS Code. You will be prompted to install the
recommended extensions:

- **RobotCode** (`d-biehl.robotcode`) — language support, test runner, debugger
- **Even Better TOML** (`tamasfe.even-better-toml`) — syntax highlighting for
  `robot.toml` / `pyproject.toml`

RobotCode will automatically detect the `.venv` created by uv and activate the
`dev` profile.

### Useful tasks

Access via `Terminal → Run Task`:

| Task | Description |
|---|---|
| Setup: install dependencies | `uv sync` |
| Setup: init Browser library | `uv run rfbrowser install` |
| Run tests (dev — headed) | Runs all tests with browser visible |
| Run tests (headless) | Runs all tests headless |
| Open results | Opens `results/log.html` |

---

## Project structure

```
.
├── pyproject.toml              # Project metadata and dependencies (uv)
├── uv.lock                     # Locked dependency versions (commit this)
├── robot.toml                  # Robot Framework / RobotCode configuration
├── .env.example                # Supabase Session-pooler credentials template
│
├── variables/
│   └── common.py               # Shared variables: BASE_URL, TIMEOUT, etc.
│
├── resources/
│   └── *.resource              # Resource files live here
│
├── tests/
│   └── *.robot                 # Robot Framework tests live here
│
├── results/                    # Generated output — gitignored
│
├── scripts/
│   ├── parse_robot.py          # output.xml → compact status JSON
│   └── publish_snapshot.py     # upsert JSON (+ run block) into Supabase
│
├── connector/
│   ├── postgres_db.py          # robotframework-dashboard custom DB class for postgres
│   └── README.md               # connector setup
│
├── .vscode/
│   ├── extensions.json         # Recommended VS Code extensions
│   ├── settings.json           # Workspace settings (RobotCode profile, interpreter)
│   └── tasks.json              # Run tasks from VS Code terminal menu
│
└── .github/
    └── workflows/
        └── robot.yml           # run → parse → publish → build & deploy dashboard
```

---

## Configuration

Configuration lives in `robot.toml`. The key profiles are:

| Profile | Headless | Console | When used |
|---|---|---|---|
| `dev` | No | verbose | Local development (VS Code default) |
| `ci` | Yes | dotted | GitHub Actions |

See `robot.toml` for all options, and the
[RobotCode config reference](https://robotcode.io/03_reference/config) for full
documentation.

### Adding environment-specific variables

Add a variable file alongside `variables/common.py`:

```python
# variables/staging.py
BASE_URL = "https://staging.example.com"
```

Then load it:
```bash
uv run robotcode --profile dev run --variablefile variables/staging.py tests/
```

Or add a dedicated profile in `robot.toml`:

```toml
[profiles.staging]
[profiles.staging.extend-variable-files]
variable-files = ["variables/staging.py"]
```

---

## CI / CD

The GitHub Actions workflow in `.github/workflows/robot.yml` runs on every push
to `main`, on pull requests, daily at 06:00 UTC, and on manual dispatch. It:

- Installs uv and runs `uv sync --frozen` (strict — fails if `uv.lock` is stale)
- Installs the Browser library (`uv run rfbrowser install`)
- Runs the suites with `--profile ci` (headless, dotted output)
- Parses `results/output.xml` and writes a job summary
- **Non-PR runs only:** publishes the snapshot to Supabase, builds the historical
  dashboard via the Postgres connector, and (optionally) deploys it to Vercel
- Uploads `results/` and the dashboard HTML as build artifacts

PR runs validate parsing but **never publish** to Supabase or deploy. See
`connector/README.md` for the historical dashboard.

> **Important:** commit `uv.lock` to version control. It ensures reproducible
> installs across all machines and CI runs.

### Repository secrets

Add these under **Settings → Secrets and variables → Actions**:

| Secret | Value |
| --- | --- |
| `PGHOST`, `PGUSER`, `PGPASSWORD` | Supabase Session pooler connection info |
| `VERCEL_TOKEN`, `VERCEL_ORG_ID`, `VERCEL_PROJECT_ID` | *(optional)* — to deploy the historical dashboard |

The non-sensitive `PGPORT` / `PGDATABASE` / `PGSSLMODE` are set inline in the
workflow.

---

## After a dependency update

If `robotframework-browser` is updated, the Playwright binaries need to be
refreshed:

```bash
uv sync
uv run rfbrowser clean-node
uv run rfbrowser install
```

`rfbrowser clean-node` removes the old Node-side binaries before reinstalling —
skipping it can cause version mismatches. This is the most common cause of
unexpected browser errors after pulling updates.

---

## Troubleshooting

**RobotCode shows "variable not found" for `${BASE_URL}` etc.**
Make sure `variables/common.py` is listed under `variable-files` in `robot.toml`,
and that the RobotCode extension has loaded the project. Try
`Ctrl/Cmd+Shift+P → RobotCode: Restart Language Server`.

**Tests fail with browser/Playwright errors after `git pull`**
Re-run `uv run rfbrowser install` — the browser binaries likely need updating.

**Wrong Python interpreter in VS Code**
`Ctrl/Cmd+Shift+P → Python: Select Interpreter` → choose `.venv` in the project root.

**`uv sync --frozen` fails in CI**
Your `uv.lock` is out of sync with `pyproject.toml`. Run `uv sync` locally,
commit the updated `uv.lock`, and push.
