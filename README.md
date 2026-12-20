# customer-integration-platform

Multi-tenant **customer data integration platform**: connect to a customer's sources (REST API,
CSV / SFTP files, webhooks), map messy fields into one canonical schema, and give each customer
its own configuration, sync history, audit log and clear error reports.

Built as a portfolio project for Forward Deployed Engineer roles (also Backend / AI/ML). Every
milestone ships a walkthrough that explains each file, the design choices and the alternatives,
so the code stays interview-explainable.

The data is **synthetic**. There are no real customers or users. Results below were measured
once on the machine named in the table; they are not production SLAs.

## Results

Recorded 2026-12-20T18:47:39Z (UTC) by `scripts/measure.py`. Full notes:
[docs/MEASUREMENTS.md](docs/MEASUREMENTS.md).

| Measurement | Result |
|---|---|
| Machine | Linux 6.12.120+ x86_64, Intel Xeon, 4 logical CPUs, 15.63 GiB MemTotal, Python 3.12.3, Postgres |
| Seed-42 Globex CSV sync+map | 231 records in 0.257315 s (53864.034864 records/min) |
| 5000 valid synthetic customer rows, sync+map | 4.997303 s (60032.378884 records/min) |
| Bad records on seed-42 Acme+Globex+Initech | 14 quarantined of 578 raw (share 0.024221) |
| Quarantine rows with a reason | 14 / 14 (share 1.000000) |
| Injected generator defects quarantined | 14 / 14 (share 1.000000) |
| Scripted onboarding of synthetic Acme REST | 6 API steps, 0.373361 s |
| Webhook duplicates | 5 identical deliveries: 1 accepted, 4 duplicate, 1 raw payload stored |

Rates use FastAPI TestClient wall time, including API and Postgres work. The REST onboarding
sync also called the local demo source over HTTP. Re-run the script on another machine rather
than treating these figures as portable.

## Quick start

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

Create a tenant, attach a REST connection pointed at the demo source, then sync.
Tenant create needs the admin key; later calls use the returned `api_key`.
The customer-engineer checklist is in [docs/CUSTOMER_ONBOARDING.md](docs/CUSTOMER_ONBOARDING.md).

```bash
curl -s -X POST localhost:8000/tenants -H 'content-type: application/json' \
  -H "X-Admin-Key: $CIP_ADMIN_KEY" \
  -d '{"slug":"acme","name":"Acme CRM"}'

curl -s -X POST localhost:8000/tenants/acme/connections -H 'content-type: application/json' \
  -H "Authorization: Bearer $API_KEY" \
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

curl -s -X POST localhost:8000/connections/1/sync -H "Authorization: Bearer $API_KEY"
curl -s localhost:8000/connections/1/raw-payloads -H "Authorization: Bearer $API_KEY"
```

CSV upload:

```bash
curl -s -X POST localhost:8000/tenants/globex/connections -H 'content-type: application/json' \
  -H "Authorization: Bearer $API_KEY" \
  -d '{"name":"billing csv","connector_type":"csv","config":{}}'
curl -s -X POST localhost:8000/connections/2/uploads \
  -H "Authorization: Bearer $API_KEY" \
  -F 'files=@data/synthetic/globex/customers.csv'
```

SFTP (Compose): user `cip`, password `cip`, port `2222`. Store the password as
connection secret `sftp_password`, or set `CIP_SFTP_PASSWORD` for the local demo.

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
  -H "Authorization: Bearer $API_KEY" \
  -d "{\"config\": $(cat mappings/acme.json)}"
curl -s -X POST localhost:8000/connections/1/map -H "Authorization: Bearer $API_KEY"
curl -s localhost:8000/connections/1/canonical -H "Authorization: Bearer $API_KEY"
curl -s localhost:8000/connections/1/quarantine -H "Authorization: Bearer $API_KEY"
```

## What it does

| Piece | What it is |
|---|---|
| Canonical schema | Customers, orders, transactions with shared date, money, email, and status normalizers |
| Connectors | REST (pagination, rate limits, retries), CSV upload, SFTP; raw payloads stored unchanged |
| Mapping | Per-connection declarative maps, canonical validation, quarantine with a reason |
| Security | Hashed API keys, tenant isolation (cross-tenant reads return 404), Fernet secrets, audit log |
| Sync | Manual and scheduled pulls, incremental REST cursors, HMAC webhooks with duplicate `event_id` handling |
| Admin UI | React + TypeScript: tenants, mapping preview, sync runs, quarantine, reprocess |

## Milestones

| | Scope | Walkthrough |
|---|---|---|
| M1 | Repo skeleton, Compose + Postgres, tenant/connection model + migrations, canonical schema, synthetic messy-data generator | [M1](docs/WALKTHROUGH_M1.md) |
| M2 | Connectors behind one interface: REST (pagination, rate limits, retries), CSV upload, SFTP; record raw payloads | [M2](docs/WALKTHROUGH_M2.md) |
| M3 | Per-tenant declarative mappings, validation against canonical schema, quarantine table for bad records | [M3](docs/WALKTHROUGH_M3.md) |
| M4 | API-key auth, strict tenant isolation, encrypted secrets, audit log | [M4](docs/WALKTHROUGH_M4.md) |
| M5 | Signed webhooks (HMAC + timestamp), idempotent processing, scheduled/manual syncs, incremental cursors | [M5](docs/WALKTHROUGH_M5.md) |
| M6 | React + TypeScript admin UI: tenants, mappings + preview, sync runs, quarantine, reprocess | [M6](docs/WALKTHROUGH_M6.md) |
| M7 | Unit/integration/contract tests, GitHub Actions, honest measurements with machine spec | [M7](docs/WALKTHROUGH_M7.md) |
| M8 | Portfolio README results table, customer-onboarding guide, interview prep with measured numbers only | [M8](docs/WALKTHROUGH_M8.md) |

Interview notes: [docs/INTERVIEW_PREP.md](docs/INTERVIEW_PREP.md).

## Tech stack

Python 3.12 · uv · FastAPI · Pydantic v2 · Postgres 16 · SQLAlchemy 2.0 + Alembic · httpx ·
paramiko · Docker Compose (Postgres + SFTP) · React + TypeScript · pytest · ruff · GitHub Actions

## Layout

```
src/cip/canonical.py           Canonical customer/order/transaction models + normalizers
src/cip/connectors/            REST, CSV, SFTP connectors + retry helper
src/cip/mapping.py             Declarative maps, canonical validation, quarantine
mappings/                      Sample maps for the three synthetic tenants
src/cip/ingest.py              Fetch via connector, store raw payloads
src/cip/demo/source.py         Local paginated REST stand-in for Acme
src/cip/db.py                  Tenants, connections, sync runs, raw payloads
src/cip/api/                   FastAPI: tenants, connections, sync, upload, webhooks
src/cip/synthetic/             Seeded messy-data generator
src/cip/worker.py              Scheduled sync poll loop
alembic/                       Database migrations
docker-compose.yml             Postgres 16 + SFTP
frontend/                      React + TypeScript admin UI
scripts/measure.py             Reproducible measurement runner
docs/MEASUREMENTS.md           Recorded measurements
docs/CUSTOMER_ONBOARDING.md    Customer-engineer onboarding guide
docs/INTERVIEW_PREP.md         Resume bullets and interview notes
docs/WALKTHROUGH_M1.md … M8    Per-milestone design notes
.github/workflows/ci.yml       Ruff, pytest (Postgres + SFTP), frontend tests
```

## Data and license

Code is MIT-licensed (see `LICENSE`). Demo data is **synthetic** (fixed seed, fabricated names and
`example.com` emails). Do not point this at real customer or personal data.
