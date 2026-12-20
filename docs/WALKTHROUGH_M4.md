# M4 walkthrough: auth, tenant isolation, secrets, audit

M4 locks the API down. Every tenant-owned query is scoped to the authenticated
tenant. Connection credentials are encrypted. Config changes and syncs are logged.

---

## 1. File by file

### `src/cip/auth.py`
API keys are `cip_` + 32 random bytes. Only `sha256(key)` is stored. Lookup
rejects unknown, revoked, or inactive tenants.

### `src/cip/secrets.py`
Fernet encrypt/decrypt of a small JSON secrets object. Requires `CIP_SECRET_KEY`.

### `src/cip/audit.py`
`write_audit` appends a row. No update/delete API.

### `src/cip/api/deps.py`
`require_admin` checks `X-Admin-Key`. `get_current_tenant` reads
`Authorization: Bearer`.

### API routers
Tenant create/list need the admin key. Everything else needs the tenant key.
Connection lookups return 404 if the id belongs to another tenant (does not
leak existence).

### `alembic/versions/0004_auth_secrets_audit.py`
`api_keys`, `connection_secrets`, `audit_logs`.

### Tests
`tests/test_isolation.py`: missing key → 401; tenant B cannot read tenant A's
connection; ciphertext does not contain the password; audit actions recorded.

---

## 2. Design choices and alternatives

### API keys vs JWT
API keys are enough for a server-to-server integration platform and match P2.
JWTs add expiry/claims complexity the admin UI does not need yet.

### SHA-256 vs bcrypt for API keys
Keys are high entropy. A slow password hash would tax every request for no
benefit.

### 404 vs 403 on cross-tenant ids
404 does not confirm that the id exists in another tenant.

### Fernet vs plaintext vs external secret manager
Fernet keeps secrets out of `connections.config` with a key from the
environment. A cloud secret manager is better in production; Fernet is enough
to explain encryption at rest here.

### Admin key for tenant bootstrap
Someone has to create the first tenant. A single env admin key is simpler than
a user table for this portfolio scope.

---

## 3. How to run M4

Set `CIP_ADMIN_KEY` and `CIP_SECRET_KEY` (see `.env.example`).

```bash
curl -X POST localhost:8000/tenants -H "X-Admin-Key: $CIP_ADMIN_KEY" \
  -H 'content-type: application/json' -d '{"slug":"acme","name":"Acme"}'
# save api_key from the response
curl localhost:8000/tenants/acme/connections -H "Authorization: Bearer $API_KEY"
```

---

## 4. Likely interview questions

**Q1. How do you enforce tenant isolation?**
The API key resolves to one tenant. Every connection/sync/payload/quarantine
query includes that `tenant_id`. Cross-tenant ids return 404.

**Q2. Why hash API keys?**
A database dump should not yield usable credentials.

**Q3. Why not put the SFTP password in config?**
Config is listed in the admin UI. Secrets live in `connection_secrets` as
Fernet ciphertext.
