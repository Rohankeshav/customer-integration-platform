"""REST incremental cursor is stored and reused."""

import httpx

from cip.connectors.rest import RestConnector
from cip.db import Base, Connection, ConnectorType, SyncCursor, Tenant
from cip.ingest import run_sync


def test_cursor_resume(sqlite_engine, session_factory):
    Base.metadata.create_all(sqlite_engine)
    calls: list[str | None] = []

    def handler(request: httpx.Request) -> httpx.Response:
        cursor = request.url.params.get("cursor")
        calls.append(cursor)
        if cursor is None:
            return httpx.Response(200, json={"items": [{"id": "1"}], "next_cursor": "c2"})
        return httpx.Response(200, json={"items": [{"id": "2"}], "next_cursor": None})

    client = httpx.Client(transport=httpx.MockTransport(handler), base_url="http://demo")
    connector = RestConnector(
        {
            "base_url": "http://demo",
            "resources": {"customers": {"path": "/customers", "pagination": "cursor"}},
        },
        client=client,
        sleeper=lambda _s: None,
    )
    assert [r.source_record_id for r in connector.fetch()] == ["1", "2"]
    assert connector.last_cursor == "c2"

    with session_factory() as session:
        tenant = Tenant(slug="acme", name="Acme")
        session.add(tenant)
        session.flush()
        connection = Connection(
            tenant_id=tenant.id,
            name="api",
            connector_type=ConnectorType.REST.value,
            config={
                "base_url": "http://demo",
                "resources": {"customers": {"path": "/customers", "pagination": "cursor"}},
            },
        )
        session.add(connection)
        session.commit()
        run_sync(session, connection, rest_client=client, sleeper=lambda _s: None)
        session.commit()
        stored = session.query(SyncCursor).one()
        assert stored.cursor == "c2"
