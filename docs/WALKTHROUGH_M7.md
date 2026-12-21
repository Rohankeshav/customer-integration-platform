# M7 walkthrough: tests, CI, and measurements

M7 adds Postgres integration tests, connector contract tests against local
servers, GitHub Actions, and a measurement script that records what this
machine actually did.

---

## 1. File by file

### `tests/test_postgres_integration.py`
Runs only when `TEST_DATABASE_URL` is set. Applies Alembic migrations, then
exercises CSV upload + mapping + quarantine, cross-tenant 404, and webhook
duplicate handling on Postgres (JSONB and real unique constraints).

### `tests/test_connector_contracts.py`
- REST: starts the demo source on a free port and checks the connector returns
  every id from the seed-42 Acme export.
- CSV: reads the generated Globex files from disk.
- SFTP: if port 2222 accepts connections, uploads one CSV to the local daemon
  and fetches it back.

### `.github/workflows/ci.yml`
Two jobs: backend (ruff, pytest with Postgres 16 and a Docker SFTP server) and
frontend (`npm test` and `npm run build`).

### `scripts/measure.py`
Writes `docs/MEASUREMENTS.md` and `docs/measurements.json` from live runs:
sync/map rates, quarantine shares, scripted onboarding time, and five
deliveries of the same webhook event.

### Existing tests
Unit tests from M1–M6 stay on in-memory SQLite so the suite stays fast when
Postgres is not running.

---

## 2. Design choices

### SQLite by default, Postgres when asked
Most tests do not need a server. The migration test already accepted
`TEST_DATABASE_URL`; M7 adds a full API path on that same switch. CI always
sets the variable.

### Contract tests vs mocks
MockTransport is enough for pagination edge cases. A contract test uses a real
HTTP server so URL building, query params, and JSON decoding go through httpx
the same way they do in production.

### Measurements are a script, not a claim in prose
The README table in M8 will copy these recorded numbers. Re-running the script
on another machine should replace the files, not be averaged by hand.

### Onboarding time is the scripted API path
The brief asks for time and steps to onboard a new customer source. A stopwatch
on a person using the UI would depend on the person. The script lists the six
HTTP calls and records their wall time, and says so in the measurement file.

---

## 3. Alternatives considered

- **pytest-postgresql / testcontainers:** more moving parts than a service
  container in GitHub Actions plus a local `cip_test` database.
- **Only unit tests in CI:** would miss Postgres JSONB and migration drift.
- **Publishing invented “typical” rates:** against the measurement rule.

---

## 4. How to run

```bash
uv run ruff check .
uv run pytest
TEST_DATABASE_URL=postgresql+psycopg://cip:cip@localhost:5432/cip_test uv run pytest

cd frontend && npm test && npm run build

TEST_DATABASE_URL=postgresql+psycopg://cip:cip@localhost:5432/cip_test \
  uv run python scripts/measure.py
```

---

## 5. Likely interview questions

**Why keep SQLite tests if production is Postgres?**  
Speed and no daemon. The Postgres job is the check that the same code works
with the real database.

**What does “bad records caught” mean here?**  
Two counts: every quarantine row should have a reason, and every generator
defect we can identify in the source files should appear in quarantine. The
measurement file records both, including any miss.

**Why is onboarding timed with curl-equivalent calls?**  
So the number is repeatable. The step list is the customer-engineer checklist;
M8 turns that into a written guide.
