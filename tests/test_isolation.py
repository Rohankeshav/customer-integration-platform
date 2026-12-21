"""Tenant isolation, API keys, encrypted secrets, and audit log."""

from fastapi.testclient import TestClient

from cip.api.app import create_app
from cip.db import Base, ConnectionSecret, make_engine, make_session_factory
from cip.secrets import decrypt_secrets
from cip.settings import Settings
from tests.conftest import (
    TEST_ADMIN_KEY,
    TEST_SECRET_KEY,
    auth_header,
    create_tenant,
    make_api_client,
)


def test_missing_key_is_401():
    client = make_api_client()
    create_tenant(client, "acme", "Acme")
    response = client.get("/tenants/acme/connections")
    assert response.status_code == 401


def test_tenant_cannot_read_another_tenants_connection():
    client = make_api_client()
    key_a = create_tenant(client, "acme", "Acme")
    key_b = create_tenant(client, "globex", "Globex")
    conn = client.post(
        "/tenants/acme/connections",
        json={"name": "csv", "connector_type": "csv", "config": {}},
        headers=auth_header(key_a),
    )
    connection_id = conn.json()["id"]

    stolen = client.get(
        f"/connections/{connection_id}/raw-payloads", headers=auth_header(key_b)
    )
    assert stolen.status_code == 404

    listed = client.get("/tenants/acme/connections", headers=auth_header(key_b))
    assert listed.status_code == 404


def test_secrets_are_encrypted_at_rest_and_audit_written():
    engine = make_engine("sqlite://")
    Base.metadata.create_all(engine)
    factory = make_session_factory(engine)
    client = TestClient(
        create_app(
            settings=Settings(admin_key=TEST_ADMIN_KEY, secret_key=TEST_SECRET_KEY),
            session_factory=factory,
        )
    )
    api_key = create_tenant(client, "acme", "Acme")
    headers = auth_header(api_key)
    conn = client.post(
        "/tenants/acme/connections",
        json={"name": "sftp", "connector_type": "sftp", "config": {"host": "localhost"}},
        headers=headers,
    )
    connection_id = conn.json()["id"]
    stored = client.put(
        f"/connections/{connection_id}/secrets",
        json={"secrets": {"sftp_password": "super-secret"}},
        headers=headers,
    )
    assert stored.status_code == 200

    with factory() as session:
        row = session.query(ConnectionSecret).one()
        assert "super-secret" not in row.ciphertext
        decoded = decrypt_secrets(TEST_SECRET_KEY, row.ciphertext)
        assert decoded["sftp_password"] == "super-secret"

    logs = client.get("/audit-logs", headers=headers)
    assert logs.status_code == 200
    actions = {item["action"] for item in logs.json()}
    assert "connection.create" in actions
    assert "connection.secrets.update" in actions
