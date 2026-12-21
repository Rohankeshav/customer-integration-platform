"""End-to-end API checks against real Postgres.

Skipped unless TEST_DATABASE_URL is set. CI sets that to a disposable database.
SQLite unit tests still cover the same routes; this file catches Postgres-only
behavior (JSONB, real migrations, unique constraints).
"""

import json
import os
import time
from pathlib import Path

import pytest
from alembic.config import Config
from fastapi.testclient import TestClient

from alembic import command
from cip.api.app import create_app
from cip.db import make_engine, make_session_factory
from cip.settings import Settings
from cip.webhooks import sign_payload
from tests.conftest import TEST_ADMIN_KEY, TEST_SECRET_KEY, auth_header, create_tenant

ROOT = Path(__file__).parent.parent
DATABASE_URL = os.environ.get("TEST_DATABASE_URL")

pytestmark = pytest.mark.skipif(
    not DATABASE_URL,
    reason="TEST_DATABASE_URL is not set",
)


def _alembic(url: str) -> Config:
    config = Config(str(ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(ROOT / "alembic"))
    config.set_main_option("sqlalchemy.url", url)
    return config


@pytest.fixture
def postgres_client():
    assert DATABASE_URL is not None
    config = _alembic(DATABASE_URL)
    command.downgrade(config, "base")
    command.upgrade(config, "head")
    engine = make_engine(DATABASE_URL)
    factory = make_session_factory(engine)
    app = create_app(
        settings=Settings(admin_key=TEST_ADMIN_KEY, secret_key=TEST_SECRET_KEY),
        session_factory=factory,
    )
    try:
        yield TestClient(app)
    finally:
        engine.dispose()
        command.downgrade(config, "base")


def test_csv_sync_map_and_quarantine_on_postgres(postgres_client, tmp_path: Path):
    client = postgres_client
    api_key = create_tenant(client, "globex", "Globex")
    headers = auth_header(api_key)
    conn = client.post(
        "/tenants/globex/connections",
        json={"name": "csv", "connector_type": "csv", "config": {}},
        headers=headers,
    )
    assert conn.status_code == 201, conn.text
    connection_id = conn.json()["id"]
    mapping = json.loads((ROOT / "mappings" / "globex.json").read_text())
    put = client.put(
        f"/connections/{connection_id}/mapping",
        json={"config": mapping},
        headers=headers,
    )
    assert put.status_code == 200, put.text

    csv_path = tmp_path / "customers.csv"
    csv_path.write_text(
        "cust_id,email,name,mobile,country,status,signup_date\n"
        'GX1,ok@example.com,"Patel, Ava",,US,active,25/12/2023\n'
        'GX2,not-an-email,"Kim, Noah",,US,active,25/12/2023\n',
        encoding="utf-8",
    )
    with csv_path.open("rb") as handle:
        uploaded = client.post(
            f"/connections/{connection_id}/uploads",
            files=[("files", ("customers.csv", handle, "text/csv"))],
            headers=headers,
        )
    assert uploaded.status_code == 200, uploaded.text
    assert uploaded.json()["records_fetched"] == 2

    mapped = client.post(f"/connections/{connection_id}/map", headers=headers)
    assert mapped.status_code == 200, mapped.text
    assert mapped.json() == {"accepted": 1, "quarantined": 1}

    quarantine = client.get(f"/connections/{connection_id}/quarantine", headers=headers)
    assert quarantine.status_code == 200
    rows = quarantine.json()
    assert len(rows) == 1
    assert rows[0]["reason"]


def test_tenant_isolation_on_postgres(postgres_client):
    client = postgres_client
    key_a = create_tenant(client, "acme", "Acme")
    key_b = create_tenant(client, "globex", "Globex")
    conn = client.post(
        "/tenants/acme/connections",
        json={"name": "rest", "connector_type": "rest", "config": {"base_url": "http://example"}},
        headers=auth_header(key_a),
    )
    connection_id = conn.json()["id"]
    stolen = client.get(
        f"/connections/{connection_id}/raw-payloads",
        headers=auth_header(key_b),
    )
    assert stolen.status_code == 404


def test_webhook_duplicate_on_postgres(postgres_client):
    client = postgres_client
    api_key = create_tenant(client, "hooks", "Hooks")
    headers = auth_header(api_key)
    conn = client.post(
        "/tenants/hooks/connections",
        json={"name": "hooks", "connector_type": "webhook", "config": {}},
        headers=headers,
    )
    connection_id = conn.json()["id"]
    secret = "whsec_pg"
    stored = client.put(
        f"/connections/{connection_id}/secrets",
        json={"secrets": {"webhook_secret": secret}},
        headers=headers,
    )
    assert stored.status_code == 200, stored.text

    body = json.dumps(
        {
            "event_id": "evt-1",
            "entity_type": "customers",
            "record": {"id": "C1", "email": "a@example.com"},
        }
    ).encode()
    timestamp = str(int(time.time()))
    signature = sign_payload(secret, timestamp, body)
    headers_hook = {
        "X-CIP-Timestamp": timestamp,
        "X-CIP-Signature": signature,
        "Content-Type": "application/json",
    }
    first = client.post(f"/webhooks/{connection_id}", content=body, headers=headers_hook)
    second = client.post(f"/webhooks/{connection_id}", content=body, headers=headers_hook)
    assert first.status_code == 200, first.text
    assert first.json()["status"] == "accepted"
    assert second.status_code == 200, second.text
    assert second.json()["status"] == "duplicate"

    payloads = client.get(f"/connections/{connection_id}/raw-payloads", headers=headers)
    assert payloads.status_code == 200
    assert len(payloads.json()) == 1
