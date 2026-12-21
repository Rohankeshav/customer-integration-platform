"""Preview and quarantine reprocess endpoints used by the admin UI."""

import json
from pathlib import Path

from tests.conftest import auth_header, create_tenant, make_api_client

ROOT = Path(__file__).parent.parent


def test_preview_and_reprocess():
    client = make_api_client()
    api_key = create_tenant(client, "globex", "Globex")
    headers = auth_header(api_key)
    conn = client.post(
        "/tenants/globex/connections",
        json={"name": "csv", "connector_type": "csv", "config": {}},
        headers=headers,
    )
    connection_id = conn.json()["id"]
    mapping = json.loads((ROOT / "mappings" / "globex.json").read_text())
    client.put(f"/connections/{connection_id}/mapping", json={"config": mapping}, headers=headers)

    preview_ok = client.post(
        f"/connections/{connection_id}/mapping/preview",
        json={
            "entity_type": "customers",
            "payload": {
                "cust_id": "GX1",
                "email": "ok@example.com",
                "name": "Patel, Ava",
                "mobile": "",
                "country": "US",
                "status": "active",
                "signup_date": "25/12/2023",
            },
        },
        headers=headers,
    )
    assert preview_ok.json()["ok"] is True
    assert preview_ok.json()["mapped"]["full_name"] == "Ava Patel"

    csv_body = (
        "cust_id,email,name,mobile,country,status,signup_date\n"
        "GX2,not-an-email,\"Kim, Noah\",,US,active,25/12/2023\n"
    )
    client.post(
        f"/connections/{connection_id}/uploads",
        files={"files": ("customers.csv", csv_body.encode(), "text/csv")},
        headers=headers,
    )
    client.post(f"/connections/{connection_id}/map", headers=headers)
    quarantine = client.get(f"/connections/{connection_id}/quarantine", headers=headers).json()
    assert quarantine[0]["status"] == "open"

    # Fix the mapping? Email is source data. Reprocess without a source fix stays quarantined.
    again = client.post(f"/quarantine/{quarantine[0]['id']}/reprocess", headers=headers)
    assert again.json()["quarantined"] == 1
