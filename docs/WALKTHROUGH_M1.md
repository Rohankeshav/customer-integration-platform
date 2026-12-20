# M1 walkthrough: skeleton, tenants/connections, canonical schema, synthetic data

This document explains every file added in M1, why it exists, and the trade-offs behind it.
Read it alongside the code; each section points at the file it describes.

**What M1 delivers:** a Python package `cip` that (1) runs against Postgres via Docker Compose,
(2) models multi-tenant `tenants` and `connections` with an Alembic migration, (3) defines a
validated canonical schema for customers / orders / transactions, and (4) generates synthetic
messy source files with a fixed seed. M1 has no connectors, mapping engine, auth or UI yet;
those build on top of this.

---

## 1. File by file

### `pyproject.toml`
The single config file for the project (PEP 621). It declares:

- **Package metadata and dependencies.** Runtime deps are intentionally small:
  - `pydantic` for the canonical schema
  - `fastapi` + `uvicorn` for the API skeleton
  - `sqlalchemy` + `alembic` + `psycopg` for Postgres
- **`[project.scripts]`**: `cip-api` and `cip-generate-synthetic` console entry points.
- **`[dependency-groups] dev`**: `pytest`, `httpx`, `ruff` — needed to develop, not to run.
- **`[build-system]`**: `hatchling` builds the package. Required because of the src layout: the
  package has to be *installed* (editable via `uv sync`) to be importable.
- **`[tool.ruff]`**: `E`/`F` basics, `I` import sorting, `UP` modern syntax, `B` likely bugs,
  `SIM` simplifications. Target is Python 3.12.
- **`[tool.pytest.ini_options]`**: tests live in `tests/`. `-ra` prints skipped/failed summaries.

### `uv.lock` and `.python-version`
`uv.lock` pins every package (and hash). Anyone who runs `uv sync` gets the same environment.
`.python-version` tells uv to use 3.12.

### `.gitignore`
Ignores `data/` (generated synthetic files), `.venv/`, tool caches, and `.env` so secrets never
get committed by accident.

### `.env.example`
Documents `DATABASE_URL`, `CIP_HOST` and `CIP_PORT`. Copy to `.env` (git-ignored). Compose and
local runs both read these.

### `LICENSE`
MIT: short, permissive, standard for portfolio code. Synthetic demo data is fabricated; there is
no third-party dataset license to worry about in M1.

### `README.md`
Project goal, M1–M8 roadmap, and copy-pasteable commands to run M1.

### `docker-compose.yml`
Postgres 16 with a named volume, port 5432, and a `pg_isready` healthcheck. M1 ships the
database service only; the API runs on the host via `uv run cip-api` so iteration stays fast.
Later milestones add API, worker, SFTP and admin UI services to the same file.

### `src/cip/__init__.py`
Marks `cip` as a package and exposes `__version__`.

### `src/cip/settings.py`
Frozen dataclass read from environment variables. One place for `DATABASE_URL` so the API and
Alembic agree. Defaults match `docker-compose.yml` (`cip`/`cip` on localhost).

### `src/cip/db.py` (tenant + connection model)
SQLAlchemy 2.0 mapped classes:

- **`Tenant`**: `slug` (unique, stable external key), `name`, optional `notes`, `is_active`,
  timestamps. All other tenant-owned rows will hang off `tenant_id`.
- **`Connection`**: belongs to a tenant, has a `connector_type` (`rest` / `csv` / `sftp` /
  `webhook`), `status`, and a JSON `config` for **non-secret** settings (base URL, path globs,
  page size). Unique `(tenant_id, name)` so a tenant cannot register two connections with the
  same display name.
- **`ConnectorType` / `ConnectionStatus`**: Python enums whose *values* are stored as plain
  strings. Avoids Postgres `ENUM` types, which are awkward to alter later.
- **Engine helpers**: same URL works for Postgres and SQLite. In-memory SQLite uses
  `StaticPool` so tests share one connection. `pool_pre_ping=True` on Postgres so a database
  restart does not break the next request.

Secrets for customer credentials are deliberately **not** in this table in M1; M4 will add
encrypted / out-of-band secret handling.

### `src/cip/canonical.py` (the most important file in M1)
Defines **what clean customer data looks like** and **how raw values are cleaned**.

- Shared helpers: `clean_text`, `parse_email`, `parse_date`, `parse_money`, `parse_currency`,
  `parse_status`.
- Date formats are tried year-first, then day-first, then month-first — so `05/02/2018` is 5
  February, and `12/28/2017` still parses as a US-style date when day-first is impossible.
- Money uses `Decimal`, strips `$` / `USD` / `RM`, handles accounting trailing-minus (`12.50-`),
  and quantizes to cents half-up. Floats go through `str()` first so binary expansions do not
  leak in.
- `CanonicalCustomer`, `CanonicalOrder`, `CanonicalTransaction`: Pydantic v2 models with
  `frozen=True` and `extra="forbid"`. Before-validators run the helpers so models accept messy
  strings or already-typed values and always end up normalized.

Putting normalization in the schema means dataset rows, mapped connector output and (later) API
payloads are cleaned by the **same** code. M3's mapping layer will target these models; M3's
quarantine table will store rows that fail them.

### `src/cip/synthetic/generate.py`
`cip-generate-synthetic` writes three fictional tenants under `data/synthetic/` (git-ignored):

| Tenant | Format | Mess deliberately included |
|---|---|---|
| **acme** | One JSON CRM export (camelCase) | US dates, `$1,234.56`, blank emails, bad dates, duplicate customer id |
| **globex** | Three CSVs (snake_case) | Day-first dates, `Last, First` names, invalid emails, EUR-ish amounts |
| **initech** | Three terse CSVs | `YYYYMMDD` / `DD-Mon-YYYY`, accounting negatives, status vocab `A`/`I`, duplicate orders, blank required fields |

Default seed is `42` (`GENERATOR_SEED`). Re-runs with the same seed produce byte-identical
manifests and files. Names come from fixed lists; emails use `example.com` / `example.org` /
`example.net` / `mail.test` — not real people.

### `src/cip/api/app.py`
FastAPI app factory with `GET /health`. Tests inject an in-memory session factory. Entry point:
`uv run cip-api`.

### `alembic/` + `alembic.ini`
- `env.py` reads `DATABASE_URL` the same way the app does.
- `versions/0001_create_tenants_and_connections.py` creates the two tables, indexes, and the
  unique constraint. JSON columns use `JSON().with_variant(JSONB(), "postgresql")` so the same
  migration works on Postgres and SQLite.
- Python-side ORM defaults (`is_active=True`, `status="active"`, `config={}`) are **not**
  duplicated as SQL `server_default`s, so `alembic.autogenerate.compare_metadata` stays empty
  after upgrade (see tests).

### `tests/`
- `test_canonical.py`: table-driven normalizer tests, rejection cases, frozen/forbid behaviour.
- `test_models.py`: tenant + connections round-trip on SQLite.
- `test_migrations.py`: upgrade → metadata matches models → insert → downgrade. Parametrized
  over SQLite and, when `TEST_DATABASE_URL` is set, Postgres.
- `test_synthetic.py`: determinism, file shapes, CLI exit code.
- `test_api.py`: `/health` returns `{"status": "ok"}`.

---

## 2. Design choices and alternatives

### src layout (`src/cip/`) vs flat layout
With a flat layout, Python can import the package "by accident" from the working directory even
if it was never installed. The src layout forces an install (`uv sync`), so every environment
imports the same way. Cost: one extra directory and a build backend. Recommended by the Python
Packaging User Guide.

### uv vs pip (+ venv + pip-tools) vs Poetry
uv creates the venv, resolves, locks (`uv.lock`) and runs commands (`uv run`) in one tool, and
reads standard `pyproject.toml`. Plain pip has no built-in lockfile. Poetry locks but is slower
and historically used a non-standard config format.

### Strings for connector types vs Postgres ENUM
Postgres enums require dedicated `ALTER TYPE` migrations to add a value and are painful to
rename or drop. Storing plain strings (validated in Python) means adding `webhook` or a future
`graphql` type is a code change, not a brittle DDL change. The trade-off is the database will
accept any string if something bypasses the ORM; M4's API layer and check constraints can
tighten that if needed.

### Canonical schema in Pydantic vs only in SQL tables
M1 does **not** create `customers` / `orders` / `transactions` SQL tables yet. The canonical
models are the contract connectors and mappers will target. Persisting normalized rows comes
with the sync pipeline (M2–M3). Keeping the contract as Pydantic first means:

- Validation and normalization are testable without a database.
- JSON Schema falls out for free (useful if an LLM ever suggests mappings — always with a human
  confirmation step, per the project brief).
- We do not invent a storage shape before we know the sync/idempotency requirements.

Alternative rejected: create empty SQL tables now. That would freeze column choices before the
quarantine and idempotency design exists.

### `Decimal` for money vs `float` vs integer cents
Floats cannot represent most decimal fractions exactly. Integer cents are correct but less
readable in fixtures and interview walkthroughs. `Decimal` quantized to cents is exact and
obvious. Same rationale as P1's receipt totals.

### Why the synthetic generator lives in the repo
Demo data must be reproducible for screenshots, tests and later measurements (records/minute,
bad-record rates). A seeded generator is smaller than committed CSVs, documents the mess on
purpose, and never risks leaking real PII. Alternative: commit static fixtures only — still
fine for unit tests, but regenerating larger load-test corpora would be manual.

### Compose: database-only vs full stack in M1
Shipping only Postgres keeps `docker compose up` fast and matches what M1 actually needs.
Running the API on the host with `uv run` gives short reload cycles. When M2+ add workers and
SFTP, they join this compose file; the `db` service definition should not need to change.

### SQLite in tests vs Postgres-only
Dual support (same pattern as P1) keeps the default `pytest` loop offline and fast. CI (M7) and
local `TEST_DATABASE_URL` runs exercise the real JSONB/Postgres path so we do not discover
dialect bugs late.

---

## 3. Facts observed from the generator (seed 42)

Measured by running `uv run cip-generate-synthetic` and reading `data/synthetic/manifest.json`.
If you change the generator, re-run and update this table — do not invent or round numbers.

| Tenant | customers | orders | transactions | Notes |
|---|---:|---:|---:|---|
| acme | 41 | 85 | 85 | JSON; 40 generated + 1 duplicate `customerId` |
| globex | 35 | 98 | 98 | CSV; day-first dates |
| initech | 31 | 53 | 52 | CSV; 30 generated customers + 1 blank-field row; duplicate `oid` adds an order without an extra transaction |

Machine used for that run: the Cloud Agent VM that built M1 (Linux, Python 3.12.3). The generator
is CPU-light; wall-clock was under a second and was not treated as a performance measurement.

---

## 4. Likely interview questions

**Q1. Why separate `tenants` from `connections`?**
A tenant is the customer of the platform; a connection is one of their data sources. One tenant
often has several sources (CRM API + nightly SFTP + webhooks). Modeling them apart lets sync
runs, credentials and mappings hang off the source that owns them, and lets us disable one
connection without disabling the tenant.

**Q2. Why is normalization in Pydantic rather than in SQL constraints or the connector?**
Connectors should record *what the source said* (raw payloads in M2). Mapping (M3) turns that
into canonical rows. If each connector cleaned values differently, quarantine reasons and evals
would measure cleaning differences instead of mapping quality. One schema means one set of
rules. SQL constraints can still enforce non-null / uniqueness on persisted rows later; they do
not replace type coercion from `"$1,007.50"` to `Decimal("1007.50")`.

**Q3. How do you handle ambiguous dates like `05/02/2018`?**
Fixed try-order: year-first, day-first, month-first. Day-first is the default for ambiguous
numeric dates. Month-first only wins when day-first cannot parse (e.g. `12/28/2017`). For a
US-only tenant, M3's mapping config can pre-normalize or pin a format before the canonical
parser runs.

**Q4. Why not store API keys in `connections.config`?**
Config is JSON that will show up in admin UIs, logs and backups. M4 will keep secrets encrypted
at rest or out of band (e.g. env / secret manager) and reference them by id. M1's column is
explicitly non-secret settings only so we do not paint ourselves into a corner.

**Q5. How is the synthetic data reproducible?**
`random.Random(seed)` with default seed `42`, fixed name lists, and deterministic file writers
(`sort_keys=True` on JSON). Tests assert two runs with the same seed produce identical
manifests.

**Q6. What does the src layout buy you?**
The package is importable only after install, so "works because of my working directory" bugs
disappear. Tests, scripts and other machines all import `cip` the same way.

**Q7. Why does the migration test use `compare_metadata`?**
It fails if the ORM models drift from the migration (forgotten column, mismatched nullability,
extra index). That is cheaper than discovering drift in production, and it documents the rule:
models and migrations must agree.

**Q8. What is deliberately *not* in M1?**
Connectors, raw payload storage, mapping DSL, quarantine, auth, webhooks, worker, admin UI, CI.
Each has a milestone. M1 only locks the skeleton, the tenant boundary, the canonical contract
and the demo data those later pieces need.
