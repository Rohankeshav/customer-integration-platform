# Measurements (M7)

These numbers were produced by `uv run python scripts/measure.py`.
They describe this machine and these synthetic inputs. They are not
production SLAs and they do not describe real customers.

Recorded at: 2026-12-20T18:47:39Z (UTC)

## Machine

- OS: Linux 6.12.120+ (x86_64)
- CPU: Intel(R) Xeon(R) Processor (4 logical CPUs)
- Memory: 15.63 GiB MemTotal
- Python: 3.12.3
- Database: PostgreSQL via TEST_DATABASE_URL (disposable database)

## Records synced per minute

Rate = records / elapsed seconds * 60. Elapsed time is wall clock from
the TestClient call start to response, including API and Postgres work.

### Seed-42 Globex CSV

- Source: seed-42 globex CSV (customers, orders, transactions)
- Records fetched: 231
- Sync wall time: 0.042959 s
- Sync rate: 322634.432585 records/min
- Map accepted / quarantined: 228 / 3
- Map wall time: 0.214356 s
- Map rate: 64658.877884 records/min
- Sync+map wall time: 0.257315 s
- Sync+map rate: 53864.034864 records/min

### Larger valid CSV (throughput)

- Source: 5000 synthetic valid customer CSV rows (not the messy fixture)
- Records fetched: 5000
- Sync wall time: 0.626504 s
- Sync rate: 478847.891972 records/min
- Map accepted / quarantined: 5000 / 0
- Map wall time: 4.370799 s
- Sync+map wall time: 4.997303 s
- Sync+map rate: 60032.378884 records/min

## Bad records caught and explained

A quarantined row counts as explained when `reason` is non-empty.
Injected defects are the rows the generator deliberately broke
(blank or invalid email, impossible date, duplicate id, blank name).

- Raw records mapped: 578
- Quarantined: 14
- Quarantine share of raw records: 0.024221
- Quarantine rows with a reason: 14
- Share of quarantines that have a reason: 1.000000
- Injected defects identified in source files: 14
- Injected defects that landed in quarantine: 14
- Share of injected defects caught: 1.000000
- Injected defects not quarantined: none

Per tenant:

- acme: raw 211, accepted 202, quarantined 9, with reason 9
- globex: raw 231, accepted 228, quarantined 3, with reason 3
- initech: raw 136, accepted 134, quarantined 2, with reason 2

## Time and steps to onboard a new customer source

- Method: scripted FastAPI TestClient calls; the REST sync fetched the demo source over local HTTP
- Steps: 6
  1. POST /tenants (admin key)
  2. POST /tenants/{slug}/connections (REST to demo source)
  3. PUT /connections/{id}/mapping
  4. POST /connections/{id}/sync
  5. POST /connections/{id}/map
  6. GET /connections/{id}/quarantine
- Wall time: 0.373361 s
- Records fetched: 211
- Accepted / quarantined: 202 / 9
- Note: Wall-clock time for the scripted API path on this machine. It is not a measurement of a human operator using the admin UI.

## Webhook duplicate handling

- Identical signed deliveries of one event_id: 5
- Accepted: 1
- Duplicate responses: 4
- Raw payloads stored: 1
- Status sequence: accepted, duplicate, duplicate, duplicate, duplicate
- Wall time for the 5 deliveries: 0.043138 s
