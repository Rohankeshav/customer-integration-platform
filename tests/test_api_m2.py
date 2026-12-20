"""M2 API: tenants, connections, CSV upload, raw payloads."""

from fastapi.testclient import TestClient

from cip.api.app import create_app
from cip.db import Base, make_engine, make_session_factory


def make_client():
    engine = make_engine("sqlite://")
    Base.metadata.create_all(engine)
    app = create_app(session_factory=make_session_factory(engine))
    return TestClient(app)


def test_create_tenant_and_csv_upload_sync():
    client = make_client()
    created = client.post("/tenants", json={"slug": "globex", "name": "Globex"})
    assert created.status_code == 201

    conn = client.post(
        "/tenants/globex/connections",
        json={"name": "billing csv", "connector_type": "csv", "config": {}},
    )
    assert conn.status_code == 201
    connection_id = conn.json()["id"]

    files = {
        "files": ("customers.csv", b"id,email\nGX1,ada@example.com\n", "text/csv"),
    }
    uploaded = client.post(f"/connections/{connection_id}/uploads", files=files)
    assert uploaded.status_code == 200
    body = uploaded.json()
    assert body["status"] == "succeeded"
    assert body["records_fetched"] == 1

    payloads = client.get(f"/connections/{connection_id}/raw-payloads")
    assert payloads.status_code == 200
    assert payloads.json()[0]["payload"]["email"] == "ada@example.com"


def test_duplicate_tenant_slug_conflict():
    client = make_client()
    assert client.post("/tenants", json={"slug": "acme", "name": "Acme"}).status_code == 201
    again = client.post("/tenants", json={"slug": "acme", "name": "Acme 2"})
    assert again.status_code == 409
