# customer-integration-platform

Multi-tenant **customer data integration platform**: connect to a customer's sources (REST API,
CSV / SFTP files, webhooks), map messy fields into one canonical schema, and give each customer
its own configuration, sync history, audit log and clear error reports.

Built as a portfolio project for Forward Deployed Engineer roles (also Backend / AI/ML). Every
milestone ships a walkthrough that explains each file, the design choices and the alternatives,
so the code stays interview-explainable.

> **Status:** M1 is in progress on this branch. Later milestones are listed below but not built
> yet. Numbers in future results tables will be measured, not invented.

## Quick start (M1)

```bash
git clone https://github.com/Rohankeshav/customer-integration-platform
cd customer-integration-platform

# Python toolchain
uv sync

# Postgres (Docker). Equivalent: any Postgres 16 and DATABASE_URL pointing at it.
docker compose up -d db
cp .env.example .env   # default URL matches compose: cip/cip@localhost:5432/cip

# Schema
uv run alembic upgrade head

# Synthetic messy source data (fixed seed → identical files every run)
uv run cip-generate-synthetic          # writes data/synthetic/ (git-ignored)

# API skeleton
uv run cip-api                         # http://127.0.0.1:8000/health  ·  docs at /docs

# Tests (SQLite in-memory by default; optional real Postgres)
uv run pytest
uv run ruff check .
TEST_DATABASE_URL=postgresql+psycopg://cip:cip@localhost:5432/cip_test uv run pytest
```

## What M1 delivers

| Piece | What it is |
|---|---|
| Repo skeleton | `uv` + `src/cip` package, ruff, pytest, MIT license, `.env.example` |
| Docker Compose | Postgres 16 with a healthcheck |
| Data model | `tenants` and `connections` (REST / CSV / SFTP / webhook), Alembic migration |
| Canonical schema | Pydantic v2 `CanonicalCustomer` / `Order` / `Transaction` with shared normalizers |
| Synthetic data | Seeded generator for three fictional tenants with deliberately messy fields |

## Milestones

| | Scope | Walkthrough |
|---|---|---|
| **M1** | Repo skeleton, Compose + Postgres, tenant/connection model + migrations, canonical schema, synthetic messy-data generator | [M1](docs/WALKTHROUGH_M1.md) |
| M2 | Connectors behind one interface: REST (pagination, rate limits, retries), CSV upload, SFTP; record raw payloads | — |
| M3 | Per-tenant declarative mappings, validation against canonical schema, quarantine table for bad records | — |
| M4 | API-key/JWT auth, strict tenant isolation, encrypted/out-of-band secrets, audit log | — |
| M5 | Signed webhooks (HMAC + timestamp), idempotent processing, scheduled/manual syncs, incremental cursors | — |
| M6 | React + TypeScript admin UI: tenants, mappings + preview, sync runs, quarantine, reprocess | — |
| M7 | Unit/integration/contract tests, GitHub Actions, honest measurements with machine spec | — |
| M8 | Portfolio README results table, customer-onboarding guide, interview prep with measured numbers only | — |

One PR per milestone into `main`. Do not start the next milestone until the current PR is reviewed.

## Tech stack

Python 3.12 · uv · FastAPI · Pydantic v2 · Postgres 16 · SQLAlchemy 2.0 + Alembic · Docker
Compose · pytest · ruff

(React admin UI, background worker, SFTP sidecar and CI land in later milestones.)

## Layout

```
src/cip/canonical.py           Canonical customer/order/transaction models + normalizers
src/cip/db.py                  SQLAlchemy Tenant + Connection models, engine helpers
src/cip/settings.py            DATABASE_URL / host / port from the environment
src/cip/api/                   FastAPI app (health in M1)
src/cip/synthetic/             Seeded messy-data generator for three demo tenants
alembic/                       Database migrations
docker-compose.yml             Postgres 16
docs/WALKTHROUGH_M1.md         File-by-file design notes and interview questions
```

## Data and license

Code is MIT-licensed (see `LICENSE`). Demo data is **synthetic** (fixed seed, fabricated names and
`example.com` emails). Do not point this at real customer or personal data.
