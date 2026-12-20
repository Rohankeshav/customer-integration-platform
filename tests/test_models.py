"""ORM insert/query behaviour for tenants and connections."""

from cip.db import Base, Connection, ConnectionStatus, ConnectorType, Tenant


def test_tenant_with_connections_round_trip(sqlite_engine, session_factory):
    Base.metadata.create_all(sqlite_engine)
    with session_factory() as session:
        tenant = Tenant(slug="acme", name="Acme CRM", notes="demo tenant")
        tenant.connections.append(
            Connection(
                name="CRM REST",
                connector_type=ConnectorType.REST.value,
                status=ConnectionStatus.ACTIVE.value,
                config={"base_url": "https://example.com/api", "page_size": 100},
            )
        )
        tenant.connections.append(
            Connection(
                name="Nightly CSV drop",
                connector_type=ConnectorType.SFTP.value,
                config={"host": "sftp.example.com", "path": "/exports/*.csv"},
            )
        )
        session.add(tenant)
        session.commit()
        tenant_id = tenant.id

    with session_factory() as session:
        stored = session.get(Tenant, tenant_id)
        assert stored is not None
        assert stored.slug == "acme"
        assert stored.is_active is True
        assert len(stored.connections) == 2
        rest = next(c for c in stored.connections if c.connector_type == "rest")
        assert rest.config["page_size"] == 100
        assert stored.created_at is not None
