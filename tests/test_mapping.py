"""Declarative mapping, canonical validation, and quarantine reasons."""

import json
from pathlib import Path

from cip.db import (
    Base,
    CanonicalRecord,
    Connection,
    ConnectorType,
    MappingConfig,
    QuarantineRecord,
    RawPayload,
    Tenant,
)
from cip.ingest import run_sync
from cip.mapping import map_payload, map_raw_payloads, validate_mapped

ROOT = Path(__file__).parent.parent


def test_acme_customer_maps_and_normalizes():
    mapping = json.loads((ROOT / "mappings" / "acme.json").read_text())
    mapped = map_payload(
        "customers",
        {
            "customerId": "ACM-1",
            "emailAddress": "Ada@Example.COM",
            "fullName": " Ada  Lovelace ",
            "phoneNumber": "555",
            "countryCode": "us",
            "accountStatus": "Active",
            "createdOn": "03/15/2023",
        },
        mapping["customers"],
    )
    data = validate_mapped("customers", mapped)
    assert data["email"] == "ada@example.com"
    assert data["status"] == "active"
    assert data["created_at"] == "2023-03-15"


def test_globex_name_and_eu_money_transforms():
    mapping = json.loads((ROOT / "mappings" / "globex.json").read_text())
    customer = validate_mapped(
        "customers",
        map_payload(
            "customers",
            {
                "cust_id": "GX1",
                "email": "a@example.com",
                "name": "Patel, Ava",
                "mobile": "",
                "country": "gb",
                "status": "active",
                "signup_date": "25/12/2023",
            },
            mapping["customers"],
        ),
    )
    assert customer["full_name"] == "Ava Patel"
    order = validate_mapped(
        "orders",
        map_payload(
            "orders",
            {
                "order_id": "O1",
                "cust_id": "GX1",
                "order_date": "25/12/2023",
                "ccy": "EUR",
                "amount": "EUR 1.234,56",
                "status": "confirmed",
            },
            mapping["orders"],
        ),
    )
    assert order["total_amount"] == "1234.56"


def test_bad_email_is_quarantined_with_reason(sqlite_engine, session_factory):
    Base.metadata.create_all(sqlite_engine)
    mapping_cfg = json.loads((ROOT / "mappings" / "globex.json").read_text())
    with session_factory() as session:
        tenant = Tenant(slug="globex", name="Globex")
        session.add(tenant)
        session.flush()
        connection = Connection(
            tenant_id=tenant.id,
            name="csv",
            connector_type=ConnectorType.CSV.value,
            config={},
        )
        session.add(connection)
        session.flush()
        mapping = MappingConfig(
            tenant_id=tenant.id, connection_id=connection.id, config=mapping_cfg
        )
        session.add(mapping)
        session.add(
            RawPayload(
                tenant_id=tenant.id,
                connection_id=connection.id,
                sync_run_id=1,
                entity_type="customers",
                source_record_id="GX1",
                payload={
                    "cust_id": "GX1",
                    "email": "not-an-email",
                    "name": "Patel, Ava",
                    "mobile": "",
                    "country": "US",
                    "status": "active",
                    "signup_date": "25/12/2023",
                },
                content_sha256="0" * 64,
            )
        )
        # raw_payloads.sync_run_id is required; create_all does not enforce FK on SQLite
        # by default, but keep the insert simple for this unit test.
        session.commit()
        counts = map_raw_payloads(
            session,
            tenant_id=tenant.id,
            connection_id=connection.id,
            mapping=mapping,
        )
        session.commit()
        assert counts == {"accepted": 0, "quarantined": 1}
        row = session.query(QuarantineRecord).one()
        assert "email" in row.reason
        assert session.query(CanonicalRecord).count() == 0


def test_csv_sync_then_map_globex(sqlite_engine, session_factory, tmp_path: Path):
    from cip.synthetic import generate_dataset

    Base.metadata.create_all(sqlite_engine)
    generate_dataset(tmp_path, seed=42)
    mapping_cfg = json.loads((ROOT / "mappings" / "globex.json").read_text())
    files = []
    for entity, id_field in (
        ("customers", "cust_id"),
        ("orders", "order_id"),
        ("transactions", "payment_id"),
    ):
        files.append(
            {
                "path": str(tmp_path / "globex" / f"{entity}.csv"),
                "entity_type": entity,
                "id_field": id_field,
            }
        )

    with session_factory() as session:
        tenant = Tenant(slug="globex", name="Globex")
        session.add(tenant)
        session.flush()
        connection = Connection(
            tenant_id=tenant.id,
            name="csv",
            connector_type=ConnectorType.CSV.value,
            config={"files": files},
        )
        session.add(connection)
        session.flush()
        mapping = MappingConfig(
            tenant_id=tenant.id, connection_id=connection.id, config=mapping_cfg
        )
        session.add(mapping)
        session.commit()
        run = run_sync(session, connection)
        session.commit()
        assert run.status == "succeeded"
        counts = map_raw_payloads(
            session,
            tenant_id=tenant.id,
            connection_id=connection.id,
            mapping=mapping,
        )
        session.commit()
        assert counts["accepted"] + counts["quarantined"] == run.records_fetched
        assert counts["accepted"] > 0
        assert counts["quarantined"] > 0
        reasons = [row.reason for row in session.query(QuarantineRecord).all()]
        assert any(reasons)
