"""Ingest stores raw payloads and records a sync run."""

from pathlib import Path

from cip.db import Base, Connection, ConnectorType, RawPayload, SyncRun, Tenant
from cip.ingest import run_sync


def test_csv_sync_stores_raw_payloads(sqlite_engine, session_factory, tmp_path: Path):
    Base.metadata.create_all(sqlite_engine)
    csv_path = tmp_path / "customers.csv"
    csv_path.write_text("id,email\nC1,a@example.com\nC2,b@example.com\n", encoding="utf-8")

    with session_factory() as session:
        tenant = Tenant(slug="globex", name="Globex")
        session.add(tenant)
        session.flush()
        connection = Connection(
            tenant_id=tenant.id,
            name="csv",
            connector_type=ConnectorType.CSV.value,
            config={
                "files": [
                    {
                        "path": str(csv_path),
                        "entity_type": "customers",
                        "id_field": "id",
                    }
                ]
            },
        )
        session.add(connection)
        session.commit()
        connection_id = connection.id

        run = run_sync(session, connection)
        session.commit()
        assert run.status == "succeeded"
        assert run.records_fetched == 2

    with session_factory() as session:
        payloads = session.query(RawPayload).filter_by(connection_id=connection_id).all()
        assert len(payloads) == 2
        assert payloads[0].payload["email"] == "a@example.com"
        stored_run = session.query(SyncRun).one()
        assert stored_run.records_fetched == 2


def test_failed_sync_records_error(sqlite_engine, session_factory):
    Base.metadata.create_all(sqlite_engine)
    with session_factory() as session:
        tenant = Tenant(slug="acme", name="Acme")
        session.add(tenant)
        session.flush()
        connection = Connection(
            tenant_id=tenant.id,
            name="csv",
            connector_type=ConnectorType.CSV.value,
            config={"files": [{"path": "/missing.csv", "entity_type": "customers"}]},
        )
        session.add(connection)
        session.commit()
        run = run_sync(session, connection)
        session.commit()
        assert run.status == "failed"
        assert run.error_message
        assert connection.status == "error"
