import { useEffect, useState } from "react";
import {
  Connection,
  Quarantine,
  SyncRun,
  Tenant,
  getMapping,
  listConnections,
  listQuarantine,
  listSyncRuns,
  listTenants,
  previewMapping,
  putMapping,
  reprocess,
  runMap,
  runSync,
} from "./api";

export default function App() {
  const [adminKey, setAdminKey] = useState("dev-admin-key");
  const [apiKey, setApiKey] = useState("");
  const [tenants, setTenants] = useState<Tenant[]>([]);
  const [slug, setSlug] = useState("");
  const [connections, setConnections] = useState<Connection[]>([]);
  const [connectionId, setConnectionId] = useState<number | null>(null);
  const [mappingText, setMappingText] = useState("{}");
  const [previewPayload, setPreviewPayload] = useState(
    JSON.stringify(
      {
        cust_id: "GX1",
        email: "ok@example.com",
        name: "Patel, Ava",
        mobile: "",
        country: "US",
        status: "active",
        signup_date: "25/12/2023",
      },
      null,
      2,
    ),
  );
  const [previewEntity, setPreviewEntity] = useState("customers");
  const [previewResult, setPreviewResult] = useState("");
  const [runs, setRuns] = useState<SyncRun[]>([]);
  const [quarantine, setQuarantine] = useState<Quarantine[]>([]);
  const [error, setError] = useState("");

  async function refreshTenants() {
    setError("");
    try {
      const rows = await listTenants(adminKey);
      setTenants(rows);
      if (!slug && rows[0]) setSlug(rows[0].slug);
    } catch (err) {
      setError(String(err));
    }
  }

  useEffect(() => {
    if (!slug || !apiKey) return;
    listConnections(slug, apiKey)
      .then((rows) => {
        setConnections(rows);
        if (rows[0]) setConnectionId(rows[0].id);
      })
      .catch((err) => setError(String(err)));
  }, [slug, apiKey]);

  useEffect(() => {
    if (!connectionId || !apiKey) return;
    Promise.all([
      listSyncRuns(connectionId, apiKey),
      listQuarantine(connectionId, apiKey),
      getMapping(connectionId, apiKey).catch(() => ({ config: {} })),
    ])
      .then(([syncRows, quarantineRows, mapping]) => {
        setRuns(syncRows);
        setQuarantine(quarantineRows);
        setMappingText(JSON.stringify(mapping.config, null, 2));
      })
      .catch((err) => setError(String(err)));
  }, [connectionId, apiKey]);

  async function saveMapping() {
    if (!connectionId) return;
    setError("");
    try {
      await putMapping(connectionId, apiKey, JSON.parse(mappingText));
    } catch (err) {
      setError(String(err));
    }
  }

  async function doPreview() {
    if (!connectionId) return;
    setError("");
    try {
      const result = await previewMapping(connectionId, apiKey, {
        entity_type: previewEntity,
        payload: JSON.parse(previewPayload),
        config: JSON.parse(mappingText),
      });
      setPreviewResult(JSON.stringify(result, null, 2));
    } catch (err) {
      setError(String(err));
    }
  }

  return (
    <main>
      <h1>Customer integration admin</h1>
      <p className="muted">
        List tenants and connections, edit mappings with a preview, inspect sync runs and
        quarantine, and reprocess a quarantined row after you fix the mapping.
      </p>
      {error ? <p className="error">{error}</p> : null}

      <div className="row">
        <section className="card">
          <h2>Auth</h2>
          <label>Admin key</label>
          <input value={adminKey} onChange={(e) => setAdminKey(e.target.value)} />
          <label>Tenant API key</label>
          <input value={apiKey} onChange={(e) => setApiKey(e.target.value)} />
          <p>
            <button onClick={refreshTenants}>Load tenants</button>
          </p>
          <label>Tenant</label>
          <select value={slug} onChange={(e) => setSlug(e.target.value)}>
            {tenants.map((tenant) => (
              <option key={tenant.id} value={tenant.slug}>
                {tenant.slug} — {tenant.name}
              </option>
            ))}
          </select>
        </section>

        <section className="card">
          <h2>Connections</h2>
          <ul>
            {connections.map((connection) => (
              <li key={connection.id}>
                <button onClick={() => setConnectionId(connection.id)}>
                  {connection.name} ({connection.connector_type}, {connection.status})
                </button>
              </li>
            ))}
          </ul>
          {connectionId ? (
            <p>
              <button
                onClick={() =>
                  runSync(connectionId, apiKey)
                    .then(() => listSyncRuns(connectionId, apiKey).then(setRuns))
                    .catch((err) => setError(String(err)))
                }
              >
                Run sync
              </button>{" "}
              <button
                onClick={() =>
                  runMap(connectionId, apiKey)
                    .then(() => listQuarantine(connectionId, apiKey).then(setQuarantine))
                    .catch((err) => setError(String(err)))
                }
              >
                Run map
              </button>
            </p>
          ) : null}
        </section>
      </div>

      <div className="row">
        <section className="card">
          <h2>Mapping</h2>
          <textarea value={mappingText} onChange={(e) => setMappingText(e.target.value)} />
          <p>
            <button onClick={saveMapping}>Save mapping</button>
          </p>
          <label>Preview entity</label>
          <select value={previewEntity} onChange={(e) => setPreviewEntity(e.target.value)}>
            <option>customers</option>
            <option>orders</option>
            <option>transactions</option>
          </select>
          <label>Sample payload</label>
          <textarea value={previewPayload} onChange={(e) => setPreviewPayload(e.target.value)} />
          <p>
            <button onClick={doPreview}>Preview</button>
          </p>
          {previewResult ? <pre>{previewResult}</pre> : null}
        </section>

        <section className="card">
          <h2>Sync runs</h2>
          <table>
            <thead>
              <tr>
                <th>id</th>
                <th>status</th>
                <th>trigger</th>
                <th>records</th>
                <th>error</th>
              </tr>
            </thead>
            <tbody>
              {runs.map((run) => (
                <tr key={run.id}>
                  <td>{run.id}</td>
                  <td>{run.status}</td>
                  <td>{run.trigger}</td>
                  <td>{run.records_fetched}</td>
                  <td>{run.error_message}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>
      </div>

      <section className="card">
        <h2>Quarantine</h2>
        <table>
          <thead>
            <tr>
              <th>id</th>
              <th>entity</th>
              <th>status</th>
              <th>reason</th>
              <th></th>
            </tr>
          </thead>
          <tbody>
            {quarantine.map((row) => (
              <tr key={row.id}>
                <td>{row.id}</td>
                <td>{row.entity_type}</td>
                <td>{row.status}</td>
                <td>{row.reason}</td>
                <td>
                  <button
                    onClick={() =>
                      reprocess(row.id, apiKey)
                        .then(() =>
                          connectionId
                            ? listQuarantine(connectionId, apiKey).then(setQuarantine)
                            : undefined,
                        )
                        .catch((err) => setError(String(err)))
                    }
                  >
                    Reprocess
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>
    </main>
  );
}
