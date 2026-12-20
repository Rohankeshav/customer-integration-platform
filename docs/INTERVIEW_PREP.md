# Interview prep

Resume bullets and talking points for this repo. Every number below is copied
from `docs/MEASUREMENTS.md`, recorded 2026-12-20T18:47:39Z (UTC) on:

- Linux 6.12.120+ (x86_64)
- Intel(R) Xeon(R) Processor, 4 logical CPUs
- 15.63 GiB MemTotal
- Python 3.12.3
- Postgres via a disposable local database

The data is synthetic. There are no real customers or users.

## Resume bullets

- Built a multi-tenant customer-integration platform (FastAPI, Postgres,
  React/TypeScript) that pulls REST, CSV, and SFTP sources, maps them to one
  canonical schema, and quarantines bad rows with a reason.
- On one recorded run, mapped 578 synthetic raw records and quarantined 14
  (share 0.024221); all 14 quarantine rows had a reason, and all 14 generator
  defects identified in the source files were quarantined.
- On the same machine, synced and mapped 5000 valid synthetic customer rows in
  4.997303 seconds (60032.378884 records/min), including API and Postgres work
  through FastAPI TestClient.
- Scripted onboarding of the synthetic Acme REST source took 6 API steps and
  0.373361 seconds on that machine.
- Delivered the same signed webhook event 5 times: 1 accepted, 4 duplicate
  responses, 1 raw payload stored.

## How to talk about the rates

The seed-42 Globex CSV sync+map rate was 53864.034864 records/min for 231
records in 0.257315 seconds. That batch is small, so the rate is sensitive to
fixed overhead. The 5000-row run is the better throughput figure, and it still
describes this laptop-class VM, not a production cluster.

Do not round these numbers up. If you re-run `scripts/measure.py`, replace the
docs with the new file.

## Design points worth explaining

- Connectors only fetch. Mapping and canonical validation are a separate step
  so a bad map can be fixed without calling the customer API again.
- Tenant isolation returns 404 for another tenant's connection id.
- API keys are stored as SHA-256 hashes. Connection secrets are Fernet
  encrypted. Webhooks use HMAC-SHA256 over `{timestamp}.{body}` with a
  300 second skew window.
- Duplicate webhook `event_id`s are recorded in `processed_events`.
- The worker is a simple poll loop, not the P2 job queue. Say why: one
  scheduled sync per connection did not need a separate queue service yet.
- SQLite keeps unit tests fast. CI also runs the API against Postgres.

## Questions to expect

**Why quarantine instead of failing the whole sync?**  
One bad email should not block the rest of the customer's file. The reason
string is what a customer engineer uses to fix the map.

**Why is onboarding timed with TestClient?**  
So the step list and wall time can be re-run. It is not a measurement of a
human using the admin UI.

**What would you not claim?**  
Real customer volume, production SLAs, or that the synthetic mess rate equals
a real export.
