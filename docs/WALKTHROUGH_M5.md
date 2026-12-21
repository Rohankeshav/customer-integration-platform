# M5 walkthrough: webhooks, idempotency, schedules, cursors

M5 adds push delivery and incremental pull.

---

## 1. File by file

### `src/cip/webhooks.py`
HMAC-SHA256 over `{timestamp}.{body}`. Rejects skew over 300 seconds. Duplicate
`event_id` per connection returns `duplicate` and does not insert another raw
payload. Unique constraint is the last line of defence under concurrent retries.

### `src/cip/api/webhooks.py`
`POST /webhooks/{connection_id}` — no tenant API key; the sender proves itself
with the signature. Secret is `webhook_secret` in connection secrets.

### `src/cip/worker.py`
Poll loop. Connections with `config.schedule_seconds` run when the last
successful sync is older than that interval. Chosen over P2's job queue because
syncs are few and long-running per connection; retries already live in the REST
connector.

### `sync_cursors`
After a cursor-paginated REST sync, `last_cursor` is stored and passed as
`start_cursor` on the next run.

### Tests
`test_webhooks.py`, `test_worker.py`, `test_cursor.py`.

---

## 2. Design choices

### HMAC + timestamp vs API key on the webhook URL
The customer system often cannot store our tenant API key. A shared webhook
secret is the usual pattern (Stripe-style).

### Idempotency table vs "upsert by source id"
The same customer can be updated by two different events. Event ids identify
deliveries; source ids identify records.

### Simple worker vs job queue
Explainable and enough for this scale. A queue would be the next step if many
tenants needed parallel syncs with leases.

---

## 3. Interview questions

**Q1. How do you stop replay attacks?**
Timestamp window plus HMAC. An old captured body fails the skew check.

**Q2. What if the same webhook is delivered twice?**
The second insert hits `processed_events` and returns duplicate. One raw payload.

**Q3. Why store a cursor?**
So the next scheduled sync does not re-download the entire customer history.
