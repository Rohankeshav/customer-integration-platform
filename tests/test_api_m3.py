"""Mapping API: put config, map, list canonical and quarantine."""

import json
from pathlib import Path

from tests.conftest import auth_header, create_tenant, make_api_client

ROOT = Path(__file__).parent.parent


def test_map_after_csv_upload():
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
    put = client.put(
        f"/connections/{connection_id}/mapping", json={"config": mapping}, headers=headers
    )
    assert put.status_code == 200

    csv_body = (
        "cust_id,email,name,mobile,country,status,signup_date\n"
        "GX1,ok@example.com,\"Patel, Ava\",,US,active,25/12/2023\n"
        "GX2,not-an-email,\"Kim, Noah\",,US,active,25/12/2023\n"
    )
    uploaded = client.post(
        f"/connections/{connection_id}/uploads",
        files={"files": ("customers.csv", csv_body.encode(), "text/csv")},
        headers=headers,
    )
    assert uploaded.json()["records_fetched"] == 2
    mapped = client.post(f"/connections/{connection_id}/map", headers=headers)
    assert mapped.status_code == 200
    assert mapped.json() == {"accepted": 1, "quarantined": 1}
    canonical = client.get(f"/connections/{connection_id}/canonical", headers=headers).json()
    assert canonical[0]["data"]["full_name"] == "Ava Patel"
    quarantine = client.get(f"/connections/{connection_id}/quarantine", headers=headers).json()
    assert "email" in quarantine[0]["reason"]
