"""M2 API: tenants, connections, CSV upload, raw payloads."""

from tests.conftest import auth_header, create_tenant, make_api_client


def test_create_tenant_and_csv_upload_sync():
    client = make_api_client()
    api_key = create_tenant(client, "globex", "Globex")
    headers = auth_header(api_key)

    conn = client.post(
        "/tenants/globex/connections",
        json={"name": "billing csv", "connector_type": "csv", "config": {}},
        headers=headers,
    )
    assert conn.status_code == 201
    connection_id = conn.json()["id"]

    files = {
        "files": ("customers.csv", b"id,email\nGX1,ada@example.com\n", "text/csv"),
    }
    uploaded = client.post(
        f"/connections/{connection_id}/uploads", files=files, headers=headers
    )
    assert uploaded.status_code == 200
    body = uploaded.json()
    assert body["status"] == "succeeded"
    assert body["records_fetched"] == 1

    payloads = client.get(f"/connections/{connection_id}/raw-payloads", headers=headers)
    assert payloads.status_code == 200
    assert payloads.json()[0]["payload"]["email"] == "ada@example.com"


def test_duplicate_tenant_slug_conflict():
    client = make_api_client()
    create_tenant(client, "acme", "Acme")
    again = client.post(
        "/tenants",
        json={"slug": "acme", "name": "Acme 2"},
        headers={"X-Admin-Key": "test-admin"},
    )
    assert again.status_code == 409
