const API = "/api";

export type Tenant = { id: number; slug: string; name: string; is_active: boolean };
export type Connection = {
  id: number;
  tenant_id: number;
  name: string;
  connector_type: string;
  status: string;
  config: Record<string, unknown>;
};
export type SyncRun = {
  id: number;
  status: string;
  trigger: string;
  records_fetched: number;
  error_message: string | null;
};
export type Quarantine = {
  id: number;
  raw_payload_id: number;
  entity_type: string;
  reason: string;
  status: string;
};

function headers(apiKey: string): HeadersInit {
  return { Authorization: `Bearer ${apiKey}`, "content-type": "application/json" };
}

async function parse<T>(response: Response): Promise<T> {
  if (!response.ok) {
    const text = await response.text();
    throw new Error(text || response.statusText);
  }
  return response.json() as Promise<T>;
}

export async function listTenants(adminKey: string): Promise<Tenant[]> {
  return parse(await fetch(`${API}/tenants`, { headers: { "X-Admin-Key": adminKey } }));
}

export async function listConnections(slug: string, apiKey: string): Promise<Connection[]> {
  return parse(await fetch(`${API}/tenants/${slug}/connections`, { headers: headers(apiKey) }));
}

export async function listSyncRuns(connectionId: number, apiKey: string): Promise<SyncRun[]> {
  return parse(
    await fetch(`${API}/connections/${connectionId}/sync-runs`, { headers: headers(apiKey) }),
  );
}

export async function listQuarantine(connectionId: number, apiKey: string): Promise<Quarantine[]> {
  return parse(
    await fetch(`${API}/connections/${connectionId}/quarantine`, { headers: headers(apiKey) }),
  );
}

export async function getMapping(connectionId: number, apiKey: string): Promise<{ config: unknown }> {
  return parse(await fetch(`${API}/connections/${connectionId}/mapping`, { headers: headers(apiKey) }));
}

export async function putMapping(
  connectionId: number,
  apiKey: string,
  config: unknown,
): Promise<unknown> {
  return parse(
    await fetch(`${API}/connections/${connectionId}/mapping`, {
      method: "PUT",
      headers: headers(apiKey),
      body: JSON.stringify({ config }),
    }),
  );
}

export async function previewMapping(
  connectionId: number,
  apiKey: string,
  body: { entity_type: string; payload: unknown; config?: unknown },
): Promise<{ ok: boolean; mapped: unknown; error: string | null }> {
  return parse(
    await fetch(`${API}/connections/${connectionId}/mapping/preview`, {
      method: "POST",
      headers: headers(apiKey),
      body: JSON.stringify(body),
    }),
  );
}

export async function runSync(connectionId: number, apiKey: string): Promise<SyncRun> {
  return parse(
    await fetch(`${API}/connections/${connectionId}/sync`, {
      method: "POST",
      headers: headers(apiKey),
    }),
  );
}

export async function runMap(connectionId: number, apiKey: string): Promise<{ accepted: number; quarantined: number }> {
  return parse(
    await fetch(`${API}/connections/${connectionId}/map`, {
      method: "POST",
      headers: headers(apiKey),
    }),
  );
}

export async function reprocess(quarantineId: number, apiKey: string): Promise<unknown> {
  return parse(
    await fetch(`${API}/quarantine/${quarantineId}/reprocess`, {
      method: "POST",
      headers: headers(apiKey),
    }),
  );
}
