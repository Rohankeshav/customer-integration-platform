# M6 walkthrough: admin UI

React + TypeScript admin for the flows an FDE actually uses: tenants,
connections, mapping + preview, sync runs, quarantine, reprocess.

---

## 1. File by file

### `frontend/`
Vite + React 19 + TypeScript. Dev server proxies `/api` to the FastAPI app.

### `frontend/src/api.ts`
Typed fetch helpers. Tenant calls send `Authorization: Bearer`. Listing tenants
uses `X-Admin-Key`.

### `frontend/src/App.tsx`
Single page: auth fields, tenant/connection pickers, mapping editor, preview,
sync run table, quarantine table with Reprocess.

### Backend additions
- `POST /connections/{id}/mapping/preview` — map + validate one sample payload
- `POST /quarantine/{id}/reprocess` — remap one raw payload after a mapping fix
- CORS for `localhost:5173`

### Tests
`frontend/src/App.test.tsx` smoke-renders the page. `tests/test_api_m6.py`
covers preview and reprocess.

---

## 2. Design choices

### One page vs a router
The admin is small. One page keeps state obvious.

### Preview on the server vs in the browser
The same Python mapping code runs in production and preview, so the UI cannot
drift from the validator.

### Reprocess vs full remap
Reprocess retries one quarantined raw payload after the mapping is fixed.
A full remap is still `POST .../map`.

---

## 3. How to run

```bash
uv run cip-api
cd frontend && npm install && npm run dev
# http://127.0.0.1:5173
```

Create a tenant with the admin key, paste the returned API key into the UI.

---

## 4. Interview questions

**Q1. Why preview on the server?**
So preview and ingest share one mapper.

**Q2. What does reprocess do?**
It re-runs mapping for that raw payload. If validation now passes, the
quarantine row is marked resolved.
