# customer-integration-platform

Multi-tenant **customer data integration platform**: connect to a customer's sources (REST API,
CSV / SFTP files, webhooks), map messy fields into one canonical schema, and give each customer
its own configuration, sync history, audit log and clear error reports.

Built as a portfolio project for Forward Deployed Engineer roles (also Backend / AI/ML). Every
milestone ships a walkthrough that explains each file, the design choices and the alternatives,
so the code stays interview-explainable.

> **Status:** M7 (tests, CI, measurements). Later milestones are listed below.
> Numbers in `docs/MEASUREMENTS.md` were measured on the machine named there.

## Quick start (M2)

```bash
git clone https://github.com/Rohankeshav/customer-integration-platform
cd customer-integration-platform

uv sync
docker compose up -d db sftp
cp .env.example .env

uv run alembic upgrade head
uv run cip-generate-synthetic

# Demo customer REST API (synthetic Acme export) on :8001
uv run cip-demo-source

# Platform API on :8000
uv run cip-api

# Admin UI on :5173 (proxies /api to :8000)
cd frontend && npm install && npm run dev
```

Create a tenant, attach a REST connection pointed at the demo source, then sync:

```bash
# Tenant create needs the admin key; later calls use the returned api_key.
curl -s -X POST localhost:8000/tenants -H 'content-type: application/json' \
  -H "X-Admin-Key: $CIP_ADMIN_KEY" \
  -d '{"slug":"acme","name":"Acme CRM"}'

curl -s -X POST localhost:8000/tenants/acme/connections -H 'content-type: application/json' \
  -d '{
    "name": "crm rest",
    "connector_type": "rest",
    "config": {
      "base_url": "http://127.0.0.1:8001",
      "page_size": 20,
      "resources": {
        "customers": {"path": "/customers", "id_field": "customerId"},
        "orders": {"path": "/orders", "id_field": "orderId"},
        "transactions": {"path": "/transactions", "id_field": "txnId"}
      }
    }
  }'

curl -s -X POST localhost:8000/connections/1/sync
curl -s localhost:8000/connections/1/raw-payloads
```

CSV upload:

```bash
curl -s -X POST localhost:8000/tenants/globex/connections -H 'content-type: application/json' \
  -d '{"name":"billing csv","connector_type":"csv","config":{}}'
curl -s -X POST localhost:8000/connections/2/uploads \
  -F 'files=@data/synthetic/globex/customers.csv'
```

SFTP (Compose): user `cip`, password `cip`, port `2222`. Put the password in
`CIP_SFTP_PASSWORD`, not in connection config.

Tests:

```bash
uv run pytest
uv run ruff check .
# Postgres integration tests (optional locally; required in CI)
TEST_DATABASE_URL=postgresql+psycopg://cip:cip@localhost:5432/cip_test uv run pytest
cd frontend && npm test && npm run build
```

Measurements (writes `docs/MEASUREMENTS.md`):

```bash
TEST_DATABASE_URL=postgresql+psycopg://cip:cip@localhost:5432/cip_test \
  uv run python scripts/measure.py
```

After a sync, load a mapping and validate:

```bash
curl -s -X PUT localhost:8000/connections/1/mapping -H 'content-type: application/json' \
  -d "{\"config\": $(cat mappings/acme.json)}"
curl -s -X POST localhost:8000/connections/1/map
curl -s localhost:8000/connections/1/canonical
curl -s localhost:8000/connections/1/quarantine
```

## What M2 delivers

| Piece | What it is |
|---|---|
| Connector interface | `fetch()` → `RawRecord` for REST, CSV, SFTP |
| REST | Page/cursor pagination, 429/`Retry-After`, retries with jittered backoff |
| CSV | Local paths or multipart upload |
| SFTP | Docker `atmoz/sftp`, password from env |
| Storage | `sync_runs` + `raw_payloads` (source JSON unchanged) |
| Demo source | Paginated Acme API with injectable 500/429 |

M1 pieces (canonical schema, synthetic generator, tenants/connections) are unchanged.

## Milestones

| | Scope | Walkthrough |
|---|---|---|
| M1 | Repo skeleton, Compose + Postgres, tenant/connection model + migrations, canonical schema, synthetic messy-data generator | [M1](docs/WALKTHROUGH_M1.md) |
| M2 | Connectors behind one interface: REST (pagination, rate limits, retries), CSV upload, SFTP; record raw payloads | [M2](docs/WALKTHROUGH_M2.md) |
| M3 | Per-tenant declarative mappings, validation against canonical schema, quarantine table for bad records | [M3](docs/WALKTHROUGH_M3.md) |
| M4 | API-key auth, strict tenant isolation, encrypted secrets, audit log | [M4](docs/WALKTHROUGH_M4.md) |
| M5 | Signed webhooks (HMAC + timestamp), idempotent processing, scheduled/manual syncs, incremental cursors | [M5](docs/WALKTHROUGH_M5.md) |
| M6 | React + TypeScript admin UI: tenants, mappings + preview, sync runs, quarantine, reprocess | [M6](docs/WALKTHROUGH_M6.md) |
| **M7** | Unit/integration/contract tests, GitHub Actions, honest measurements with machine spec | [M7](docs/WALKTHROUGH_M7.md) |
| M8 | Portfolio README results table, customer-onboarding guide, interview prep with measured numbers only | — |

## Tech stack

Python 3.12 · uv · FastAPI · Pydantic v2 · Postgres 16 · SQLAlchemy 2.0 + Alembic · httpx ·
paramiko · Docker Compose (Postgres + SFTP) · pytest · ruff

## Layout

```
src/cip/canonical.py           Canonical customer/order/transaction models + normalizers
src/cip/connectors/            REST, CSV, SFTP connectors + retry helper
src/cip/mapping.py             Declarative maps, canonical validation, quarantine
mappings/                      Sample maps for the three synthetic tenants
src/cip/ingest.py              Fetch via connector, store raw payloads
src/cip/demo/source.py         Local paginated REST stand-in for Acme
src/cip/db.py                  Tenants, connections, sync runs, raw payloads
src/cip/api/                   FastAPI: tenants, connections, sync, upload
src/cip/synthetic/             Seeded messy-data generator
alembic/                       Database migrations
docker-compose.yml             Postgres 16 + SFTP
docs/WALKTHROUGH_M1.md         M1 design notes
docs/WALKTHROUGH_M2.md         M2 design notes
docs/WALKTHROUGH_M3.md         M3 design notes
docs/WALKTHROUGH_M4.md         M4 design notes
docs/WALKTHROUGH_M5.md         M5 design notes
docs/WALKTHROUGH_M6.md         M6 design notes
docs/WALKTHROUGH_M7.md         M7 design notes
docs/MEASUREMENTS.md           Recorded M7 measurements
scripts/measure.py             Reproducible measurement runner
.github/workflows/ci.yml       Ruff, pytest (Postgres + SFTP), frontend tests
frontend/                      React + TypeScript admin UI
```

## Data and license

Code is MIT-licensed (see `LICENSE`). Demo data is **synthetic** (fixed seed, fabricated names and
`example.com` emails). Do not point this at real customer or personal data.
