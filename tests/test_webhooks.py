"""Webhook HMAC, timestamp skew, and duplicate event ids."""

import json
import time

from fastapi.testclient import TestClient

from cip.api.app import create_app
from cip.db import Base, ProcessedEvent, RawPayload, make_engine, make_session_factory
from cip.settings import Settings
from cip.webhooks import sign_payload
from tests.conftest import TEST_ADMIN_KEY, TEST_SECRET_KEY, auth_header, create_tenant


def _client():
    engine = make_engine("sqlite://")
    Base.metadata.create_all(engine)
    factory = make_session_factory(engine)
    app = create_app(
        settings=Settings(admin_key=TEST_ADMIN_KEY, secret_key=TEST_SECRET_KEY),
        session_factory=factory,
    )
    return TestClient(app), factory


def test_webhook_accepts_once_and_ignores_duplicate():
    client, factory = _client()
    api_key = create_tenant(client, "acme", "Acme")
    headers = auth_header(api_key)
    conn = client.post(
        "/tenants/acme/connections",
        json={"name": "hooks", "connector_type": "webhook", "config": {}},
        headers=headers,
    )
    connection_id = conn.json()["id"]
    secret = "whsec_test"
    client.put(
        f"/connections/{connection_id}/secrets",
        json={"secrets": {"webhook_secret": secret}},
        headers=headers,
    )
    body = {
        "event_id": "evt_1",
        "entity_type": "customers",
        "record": {"id": "C1", "email": "a@example.com"},
    }
    raw = json.dumps(body).encode()
    ts = str(int(time.time()))
    sig = sign_payload(secret, ts, raw)
    first = client.post(
        f"/webhooks/{connection_id}",
        content=raw,
        headers={
            "X-CIP-Timestamp": ts,
            "X-CIP-Signature": sig,
            "content-type": "application/json",
        },
    )
    assert first.status_code == 200
    assert first.json()["status"] == "accepted"
    second = client.post(
        f"/webhooks/{connection_id}",
        content=raw,
        headers={
            "X-CIP-Timestamp": ts,
            "X-CIP-Signature": sig,
            "content-type": "application/json",
        },
    )
    assert second.json()["status"] == "duplicate"
    with factory() as session:
        assert session.query(RawPayload).count() == 1
        assert session.query(ProcessedEvent).count() == 1


def test_webhook_rejects_bad_signature_and_stale_timestamp():
    client, _factory = _client()
    api_key = create_tenant(client, "acme", "Acme")
    headers = auth_header(api_key)
    conn = client.post(
        "/tenants/acme/connections",
        json={"name": "hooks", "connector_type": "webhook", "config": {}},
        headers=headers,
    )
    connection_id = conn.json()["id"]
    client.put(
        f"/connections/{connection_id}/secrets",
        json={"secrets": {"webhook_secret": "whsec_test"}},
        headers=headers,
    )
    raw = b'{"event_id":"evt_2","entity_type":"customers","record":{"id":"C2"}}'
    ts = str(int(time.time()))
    bad = client.post(
        f"/webhooks/{connection_id}",
        content=raw,
        headers={"X-CIP-Timestamp": ts, "X-CIP-Signature": "00" * 32},
    )
    assert bad.status_code == 401
    stale_ts = str(int(time.time()) - 10_000)
    stale_sig = sign_payload("whsec_test", stale_ts, raw)
    stale = client.post(
        f"/webhooks/{connection_id}",
        content=raw,
        headers={"X-CIP-Timestamp": stale_ts, "X-CIP-Signature": stale_sig},
    )
    assert stale.status_code == 401
