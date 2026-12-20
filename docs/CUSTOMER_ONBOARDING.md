# Customer onboarding guide

Written for a customer engineer connecting one new source to this platform.
The examples use the synthetic demo data in this repo. Do not load real
customer or personal data into a local demo.

## Before you start

1. Copy `.env.example` to `.env` and set `CIP_ADMIN_KEY` and `CIP_SECRET_KEY`.
2. Start Postgres (and SFTP if the source is files on SFTP):

   ```bash
   docker compose up -d db sftp
   uv run alembic upgrade head
   uv run cip-api
   ```

3. Create the tenant. The response includes `api_key` once. Store it; later
   calls send `Authorization: Bearer <api_key>`.

   ```bash
   curl -s -X POST localhost:8000/tenants \
     -H "content-type: application/json" \
     -H "X-Admin-Key: $CIP_ADMIN_KEY" \
     -d '{"slug":"acme","name":"Acme CRM"}'
   ```

## Connect the source

Pick one connector.

### REST API

```bash
curl -s -X POST localhost:8000/tenants/acme/connections \
  -H "content-type: application/json" \
  -H "Authorization: Bearer $API_KEY" \
  -d '{
    "name": "crm rest",
    "connector_type": "rest",
    "config": {
      "base_url": "https://customer.example",
      "page_size": 50,
      "resources": {
        "customers": {"path": "/customers", "id_field": "customerId"},
        "orders": {"path": "/orders", "id_field": "orderId"},
        "transactions": {"path": "/transactions", "id_field": "txnId"}
      }
    }
  }'
```

Put API tokens in connection secrets. REST merges `secrets.headers` over
`config.headers`:

```bash
curl -s -X PUT localhost:8000/connections/1/secrets \
  -H "content-type: application/json" \
  -H "Authorization: Bearer $API_KEY" \
  -d '{"secrets":{"headers":{"Authorization":"Bearer ..."}}}'
```

### CSV upload

Create a `csv` connection, then upload files whose names contain
`customers`, `orders`, or `transactions`:

```bash
curl -s -X POST localhost:8000/connections/2/uploads \
  -H "Authorization: Bearer $API_KEY" \
  -F 'files=@customers.csv' \
  -F 'files=@orders.csv' \
  -F 'files=@transactions.csv'
```

### SFTP

Create an `sftp` connection with host, port, username, and remote directory.
Store the password with `PUT /connections/{id}/secrets` as `sftp_password`.
The local Compose demo also accepts `CIP_SFTP_PASSWORD` (`cip` / `cip`,
port 2222). Then `POST /connections/{id}/sync`.

### Webhooks

Create a `webhook` connection and store `webhook_secret`. The customer signs
each delivery:

- Header `X-CIP-Timestamp`: unix seconds
- Header `X-CIP-Signature`: hex HMAC-SHA256 of `{timestamp}.{raw_body}`
- Body: `event_id`, `entity_type`, `record`

`POST /webhooks/{connection_id}` does not use the tenant API key. A repeated
`event_id` returns `duplicate` and is not stored again.

## Map fields

Write a declarative map from the customer's column names to the canonical
fields (`external_id`, `email`, `full_name`, and so on). Samples live in
`mappings/`.

```bash
curl -s -X PUT localhost:8000/connections/1/mapping \
  -H "content-type: application/json" \
  -H "Authorization: Bearer $API_KEY" \
  -d "{\"config\": $(cat mappings/acme.json)}"
```

Preview one sample payload before a full map:

```bash
curl -s -X POST localhost:8000/connections/1/mapping/preview \
  -H "content-type: application/json" \
  -H "Authorization: Bearer $API_KEY" \
  -d '{"entity_type":"customers","payload":{...}}'
```

The admin UI at `http://127.0.0.1:5173` can do the same preview.

## Sync, inspect, fix

1. `POST /connections/{id}/sync` (REST/SFTP) or upload CSVs.
2. `POST /connections/{id}/map`.
3. `GET /connections/{id}/canonical` for accepted rows.
4. `GET /connections/{id}/quarantine` for rejected rows and the reason.
5. Fix the mapping or the source row.
6. `POST /quarantine/{id}/reprocess` for one row, or map again for the batch.

A measured scripted onboarding of the synthetic Acme REST source took
**6 API steps** and **0.373361 seconds** on the machine named in
`docs/MEASUREMENTS.md`. That time is the script, not a person in the UI.

## What to hand back to the customer

- Sync run status and record counts
- Quarantine list with reasons (invalid email, bad date, duplicate id)
- Confirmation that the other tenant's API key cannot read this connection
  (cross-tenant reads return 404)
