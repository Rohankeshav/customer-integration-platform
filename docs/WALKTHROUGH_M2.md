# M2 walkthrough: connectors and raw payloads

Read this with the code. M2 adds one connector interface, three pull connectors
(REST, CSV, SFTP), and tables that store every fetched record unchanged.

**What M2 delivers:** given a `Connection`, the platform can pull source records
and write them to `raw_payloads` under a `sync_runs` row. Mapping into the
canonical schema is M3. Webhooks are M5 (they push; they do not `fetch`).

---

## 1. File by file

### `src/cip/connectors/base.py`
`RawRecord` is one source row: `entity_type`, original `payload` dict, optional
`source_record_id` and `filename`. `Connector` is a Protocol with `fetch()`.
`ConnectorError` fails the sync run with a message an operator can read.

### `src/cip/connectors/retry.py`
HTTP helper used by the REST connector. Retries transport errors, 429, and 5xx.
Honours integer `Retry-After`. Backoff is full jitter, same family as P2:
`uniform(0, min(cap, base * 2^(attempt-1)))`. 4xx other than 429 is returned
immediately. `sleeper` is injectable so tests do not wait.

### `src/cip/connectors/rest.py`
Reads `config.resources` (`customers` / `orders` / `transactions`). Supports
page, cursor, or no pagination. Stops a page loop when a page is short or empty.
Detects a repeated cursor so a buggy API cannot loop forever.

### `src/cip/connectors/csv_file.py`
Parses CSV bytes with the header row as payload keys. Local paths or an upload
map. Entity type comes from config or from the filename containing
`customers` / `orders` / `transactions`.

### `src/cip/connectors/sftp.py`
Lists a remote directory, downloads names matching `file_glob`, parses CSV.
Password comes from `CIP_SFTP_PASSWORD` (or `password_env`), not from JSON
config. Tests inject a fake client. Compose runs `atmoz/sftp` on port 2222.

### `src/cip/connectors/factory.py`
`build_connector(connection)` switches on `connector_type`. Webhook raises:
those connections receive pushes in M5.

### `src/cip/ingest.py`
`run_sync` opens a `SyncRun`, stores each `RawRecord` as a `RawPayload` with a
SHA-256 of the canonical JSON, then marks the run succeeded or failed.

### `src/cip/demo/source.py`
`cip-demo-source` serves the synthetic Acme JSON with page/cursor pagination
and optional injected 500 / 429 responses.

### `src/cip/api/tenants.py` and `src/cip/api/syncs.py`
Unauthenticated CRUD and manual sync/upload. Auth is M4 on purpose so M2 stays
about connectors.

### `alembic/versions/0002_sync_runs_and_raw_payloads.py`
Creates `sync_runs` and `raw_payloads`.

### `docker-compose.yml`
Adds the SFTP service next to Postgres.

### Tests
- `tests/test_retry.py` — 429 then 200, no retry on 404, give up after N tries
- `tests/test_connectors.py` — page + cursor REST, CSV, fake SFTP
- `tests/test_ingest.py` — payloads stored; missing file fails the run
- `tests/test_api_m2.py` — tenant + CSV upload through HTTP
- `tests/test_demo_source.py` — Acme export paginates (41 customers at seed 42)

---

## 2. Design choices and alternatives

### One `fetch()` interface vs a class hierarchy with many methods
Callers (ingest, later the worker) only need records. Pagination and SFTP
listing stay inside each connector. A fatter interface (`connect`, `list`,
`page`) would leak source details into ingest.

### Store raw payloads vs map on the way in
If mapping lived in the connector, a mapping fix would require re-calling the
customer's API (rate limits, cost, "the file is gone"). Raw storage makes
reprocess in M6 a database operation.

### httpx vs requests
httpx is already a FastAPI/Starlette test dependency, supports timeouts
cleanly, and `MockTransport` lets connector tests run without a network.

### paramiko vs a subprocess `sftp` CLI
paramiko is a library call we can fake in tests. Shelling out to `sftp` is
harder to test and messier with passwords.

### Password in env vs in `connections.config`
Config is shown in admin UIs and logs. M1 already said config is non-secret.
M4 encrypts secrets; M2 uses an env var so we do not store the password in JSON.

### Page pagination default vs cursor-only
Many billing CSV-to-API facades still use `page`/`page_size`. Cursor is
supported because large APIs prefer it. Both are config, not code forks.

### Sync runs in M2 vs waiting for M5
A fetch without a run row has nowhere to hang errors and counts. M5 adds
schedules, cursors and webhook-triggered runs on the same table.

---

## 3. How to run M2

```bash
uv sync
docker compose up -d db sftp
cp .env.example .env
uv run alembic upgrade head
uv run cip-generate-synthetic
uv run cip-demo-source          # terminal 1, :8001
uv run cip-api                  # terminal 2, :8000
```

Create a tenant and a REST connection (see README), then
`POST /connections/{id}/sync`. CSV: `POST /connections/{id}/uploads`.

SFTP demo: copy CSVs into the container upload dir, set connection config
`host=localhost`, `port=2222`, `username=cip`, `remote_dir=/upload`.

---

## 4. Likely interview questions

**Q1. Why keep raw payloads?**
So mapping is replayable. Customer APIs are rate-limited and files disappear
from SFTP drops. The raw table is the system's memory of what arrived.

**Q2. How do you handle 429?**
Retry with `Retry-After` when it is numeric seconds, otherwise jittered
backoff. After `max_attempts` the connector raises and the sync run is failed.

**Q3. Why is the SFTP password not in config?**
Config is not a secret store. Env now, encrypted secret in M4.

**Q4. What does the connector *not* do?**
It does not rename fields, parse dates, or drop bad rows. That is M3, so
connector bugs and mapping bugs stay separable.
