"""Scheduled sync selection."""

import datetime as dt

from cip.db import Base, Connection, ConnectorType, SyncRun, Tenant
from cip.worker import due_connections


def test_due_when_never_synced_and_not_due_when_recent(sqlite_engine, session_factory):
    Base.metadata.create_all(sqlite_engine)
    with session_factory() as session:
        tenant = Tenant(slug="acme", name="Acme")
        session.add(tenant)
        session.flush()
        scheduled = Connection(
            tenant_id=tenant.id,
            name="rest",
            connector_type=ConnectorType.CSV.value,
            config={"schedule_seconds": 60, "files": []},
        )
        idle = Connection(
            tenant_id=tenant.id,
            name="manual",
            connector_type=ConnectorType.CSV.value,
            config={},
        )
        session.add_all([scheduled, idle])
        session.commit()
        due = due_connections(session)
        assert [c.name for c in due] == ["rest"]

        session.add(
            SyncRun(
                tenant_id=tenant.id,
                connection_id=scheduled.id,
                status="succeeded",
                trigger="scheduled",
                records_fetched=0,
                finished_at=dt.datetime.now(dt.UTC),
            )
        )
        session.commit()
        assert due_connections(session) == []
