# M3 walkthrough: mapping, canonical validation, quarantine

M3 turns raw payloads into canonical customers / orders / transactions. Bad rows
go to `quarantine_records` with a reason. Nothing is silently dropped.

---

## 1. File by file

### `src/cip/mapping.py`
`map_payload` renames fields using the connection's config. A field is either a
source column name or `{source, value_map, transform, default}`. Transforms:
`last_comma_first` (Globex names) and `eu_money` (`EUR 1.234,56` → `1234.56`).
`validate_mapped` runs the M1 Pydantic models. `map_raw_payloads` upserts
`canonical_records` and writes quarantine rows for validation errors, missing
entity maps, and duplicate `external_id`s in the same batch.

### `mappings/*.json`
Sample maps for the three synthetic tenants. They are documentation and test
fixtures, not hardcoded into the engine.

### `src/cip/api/mappings.py`
`PUT/GET .../mapping`, `POST .../map`, list canonical and quarantine.

### `alembic/versions/0003_mapping_canonical_quarantine.py`
Adds `mapping_configs`, `canonical_records`, `quarantine_records`.

### Tests
`tests/test_mapping.py` and `tests/test_api_m3.py`. The Globex seed-42 run
asserts accepted + quarantined equals records fetched, and that some rows
quarantine (the generator injects invalid emails on purpose).

---

## 2. Design choices and alternatives

### Declarative JSON vs Python mapper per tenant
Onboarding a customer should be a config change, not a code deploy. JSON is
inspectable in the admin UI (M6 preview).

### Validate with the canonical models vs a second schema
One set of rules. Mapping bugs and dirty source data both surface as the same
quarantine reasons.

### Quarantine vs skip vs fail the whole sync
Failing the sync hides the good rows. Skipping hides the bad ones. Quarantine
keeps both, with the reason an FDE can take back to the customer.

### Upsert canonical rows vs append-only history
The current clean record is what downstream systems want. Raw payloads remain
the history.

### Named transforms vs a general expression language
Two transforms cover the synthetic mess. A full expression language is harder
to explain and easier to get wrong.

---

## 3. How to run M3

After an M2 sync, PUT the matching `mappings/<tenant>.json` and POST `/map`.

```bash
uv run alembic upgrade head
# after sync:
curl -X PUT localhost:8000/connections/1/mapping -H 'content-type: application/json' \
  -d "{\"config\": $(cat mappings/acme.json)}"
curl -X POST localhost:8000/connections/1/map
curl localhost:8000/connections/1/quarantine
```

---

## 4. Likely interview questions

**Q1. Why map after storing raw payloads?**
Re-mapping after a config fix does not re-fetch the customer system.

**Q2. What is in a quarantine reason?**
The Pydantic field errors, a missing mapping, or a duplicate id. The operator
can see *why* the row failed.

**Q3. Why value_map for status?**
Initech sends `A`/`I`. Canonical status is `active`/`inactive`. The map is
per tenant, which is the point of declarative config.
