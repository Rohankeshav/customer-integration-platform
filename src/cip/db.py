"""Database tables and connection setup (SQLAlchemy 2.0 ORM).

Tables:
  - `tenants`: one row per customer of the platform
  - `connections`: one data source belonging to a tenant (REST, CSV, SFTP, webhook)
  - `sync_runs`: one pull (or later, webhook batch) against a connection
  - `raw_payloads`: the source records exactly as fetched, before mapping
  - `mapping_configs`: per-connection declarative field maps
  - `canonical_records`: validated customers / orders / transactions
  - `quarantine_records`: rows that failed mapping or validation, with the reason
  - `api_keys`: hashed tenant API keys
  - `connection_secrets`: Fernet-encrypted credentials, never stored in config
  - `audit_logs`: config changes and syncs
  - `processed_events`: webhook/event ids already applied (idempotency)
  - `sync_cursors`: incremental pull position per connection

The schema itself is created and changed by Alembic migrations (`alembic/versions/`),
never by the app at startup.

The same code runs on Postgres (Docker, production) and SQLite (local runs, fast tests).
`JSON().with_variant(JSONB, "postgresql")` uses Postgres' binary JSON type when available.

Secrets for customer credentials are *not* stored here in M1. Connection `config` holds
non-secret settings only (base URL, path patterns, pagination keys). Credential handling
arrives in M4.
"""

import datetime as dt
import enum
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from sqlalchemy import (
    JSON,
    DateTime,
    ForeignKey,
    String,
    Text,
    UniqueConstraint,
    create_engine,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.engine import Engine
from sqlalchemy.orm import (
    DeclarativeBase,
    Mapped,
    Session,
    mapped_column,
    relationship,
    sessionmaker,
)
from sqlalchemy.pool import StaticPool

JsonType = JSON().with_variant(JSONB(), "postgresql")


class ConnectorType(enum.StrEnum):
    """How we pull (or receive) data for a connection.

    Stored as plain strings in the database so adding a type does not need a migration
    that alters an enum type (Postgres enum alterations are awkward).
    """

    REST = "rest"
    CSV = "csv"
    SFTP = "sftp"
    WEBHOOK = "webhook"


class ConnectionStatus(enum.StrEnum):
    ACTIVE = "active"
    DISABLED = "disabled"
    ERROR = "error"


class Base(DeclarativeBase):
    pass


class Tenant(Base):
    """A customer of the platform. All other rows hang off this via tenant_id."""

    __tablename__ = "tenants"

    id: Mapped[int] = mapped_column(primary_key=True)
    # Stable URL/API key: "acme-corp". Unique so we can look tenants up without exposing ids.
    slug: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(255))
    # Free-form notes for the onboarding engineer; not used by the sync pipeline.
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_active: Mapped[bool] = mapped_column(default=True)
    created_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    connections: Mapped[list["Connection"]] = relationship(
        back_populates="tenant", cascade="all, delete-orphan"
    )


class Connection(Base):
    """One data source for a tenant (e.g. their CRM REST API, or an SFTP drop folder)."""

    __tablename__ = "connections"
    __table_args__ = (
        # A tenant cannot have two connections with the same display name.
        UniqueConstraint("tenant_id", "name", name="uq_connections_tenant_name"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(255))
    connector_type: Mapped[str] = mapped_column(String(32), index=True)
    status: Mapped[str] = mapped_column(String(32), default=ConnectionStatus.ACTIVE.value)
    # Non-secret connector settings: base_url, path_glob, page_size, etc.
    # Shape depends on connector_type; validated in the connector layer (M2).
    config: Mapped[dict[str, Any]] = mapped_column(JsonType, default=dict)
    created_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    tenant: Mapped[Tenant] = relationship(back_populates="connections")
    sync_runs: Mapped[list["SyncRun"]] = relationship(
        back_populates="connection", cascade="all, delete-orphan"
    )
    raw_payloads: Mapped[list["RawPayload"]] = relationship(
        back_populates="connection", cascade="all, delete-orphan"
    )


class SyncRunStatus(enum.StrEnum):
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"


class SyncRun(Base):
    """One fetch against a connection. Mapping (M3) reads the raw payloads this run stored."""

    __tablename__ = "sync_runs"

    id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"), index=True)
    connection_id: Mapped[int] = mapped_column(
        ForeignKey("connections.id", ondelete="CASCADE"), index=True
    )
    status: Mapped[str] = mapped_column(String(32), default=SyncRunStatus.RUNNING.value)
    trigger: Mapped[str] = mapped_column(String(32), default="manual")
    records_fetched: Mapped[int] = mapped_column(default=0)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    finished_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    connection: Mapped[Connection] = relationship(back_populates="sync_runs")
    raw_payloads: Mapped[list["RawPayload"]] = relationship(back_populates="sync_run")


class RawPayload(Base):
    """One source record, stored exactly as the connector received it.

    Mapping and quarantine (M3) read from this table. Keeping the raw payload means a
    mapping bug can be fixed and re-run without calling the customer's API again.
    """

    __tablename__ = "raw_payloads"

    id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"), index=True)
    connection_id: Mapped[int] = mapped_column(
        ForeignKey("connections.id", ondelete="CASCADE"), index=True
    )
    sync_run_id: Mapped[int] = mapped_column(
        ForeignKey("sync_runs.id", ondelete="CASCADE"), index=True
    )
    entity_type: Mapped[str] = mapped_column(String(32), index=True)
    source_record_id: Mapped[str | None] = mapped_column(String(255), nullable=True, index=True)
    payload: Mapped[dict[str, Any]] = mapped_column(JsonType)
    content_sha256: Mapped[str] = mapped_column(String(64), index=True)
    filename: Mapped[str | None] = mapped_column(String(255), nullable=True)
    fetched_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    connection: Mapped[Connection] = relationship(back_populates="raw_payloads")
    sync_run: Mapped[SyncRun] = relationship(back_populates="raw_payloads")


class MappingConfig(Base):
    """Declarative map from one connection's source fields to the canonical schema."""

    __tablename__ = "mapping_configs"
    __table_args__ = (
        UniqueConstraint("connection_id", name="uq_mapping_configs_connection_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"), index=True)
    connection_id: Mapped[int] = mapped_column(
        ForeignKey("connections.id", ondelete="CASCADE"), index=True
    )
    # {entity_type: {canonical_field: source_field | {source, value_map, transform, default}}}
    config: Mapped[dict[str, Any]] = mapped_column(JsonType, default=dict)
    updated_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class CanonicalRecord(Base):
    """One validated canonical customer, order, or transaction."""

    __tablename__ = "canonical_records"
    __table_args__ = (
        UniqueConstraint(
            "tenant_id",
            "entity_type",
            "external_id",
            name="uq_canonical_tenant_entity_external",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"), index=True)
    connection_id: Mapped[int] = mapped_column(
        ForeignKey("connections.id", ondelete="CASCADE"), index=True
    )
    raw_payload_id: Mapped[int | None] = mapped_column(
        ForeignKey("raw_payloads.id", ondelete="SET NULL"), nullable=True
    )
    entity_type: Mapped[str] = mapped_column(String(32), index=True)
    external_id: Mapped[str] = mapped_column(String(128), index=True)
    data: Mapped[dict[str, Any]] = mapped_column(JsonType)
    updated_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class QuarantineRecord(Base):
    """A raw payload that could not be mapped or validated, with the reason."""

    __tablename__ = "quarantine_records"

    id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"), index=True)
    connection_id: Mapped[int] = mapped_column(
        ForeignKey("connections.id", ondelete="CASCADE"), index=True
    )
    raw_payload_id: Mapped[int] = mapped_column(
        ForeignKey("raw_payloads.id", ondelete="CASCADE"), index=True
    )
    entity_type: Mapped[str] = mapped_column(String(32), index=True)
    reason: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(32), default="open")
    created_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class ApiKey(Base):
    """Hashed tenant API key. Plaintext is shown once at creation."""

    __tablename__ = "api_keys"

    id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"), index=True)
    key_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    created_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    revoked_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ConnectionSecret(Base):
    """Encrypted credentials for one connection."""

    __tablename__ = "connection_secrets"
    __table_args__ = (
        UniqueConstraint("connection_id", name="uq_connection_secrets_connection_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"), index=True)
    connection_id: Mapped[int] = mapped_column(
        ForeignKey("connections.id", ondelete="CASCADE"), index=True
    )
    ciphertext: Mapped[str] = mapped_column(Text)
    updated_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class AuditLog(Base):
    """One auditable event: tenant created, mapping changed, sync ran, etc."""

    __tablename__ = "audit_logs"

    id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int | None] = mapped_column(
        ForeignKey("tenants.id", ondelete="SET NULL"), nullable=True, index=True
    )
    actor: Mapped[str] = mapped_column(String(64))
    action: Mapped[str] = mapped_column(String(64), index=True)
    details: Mapped[dict[str, Any]] = mapped_column(JsonType, default=dict)
    created_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class ProcessedEvent(Base):
    """One webhook (or other) event id that has already been applied."""

    __tablename__ = "processed_events"
    __table_args__ = (
        UniqueConstraint("connection_id", "event_id", name="uq_processed_events_connection_event"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"), index=True)
    connection_id: Mapped[int] = mapped_column(
        ForeignKey("connections.id", ondelete="CASCADE"), index=True
    )
    event_id: Mapped[str] = mapped_column(String(255))
    created_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class SyncCursor(Base):
    """Where the next incremental sync should resume for a connection."""

    __tablename__ = "sync_cursors"
    __table_args__ = (UniqueConstraint("connection_id", name="uq_sync_cursors_connection_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"), index=True)
    connection_id: Mapped[int] = mapped_column(
        ForeignKey("connections.id", ondelete="CASCADE"), index=True
    )
    cursor: Mapped[str | None] = mapped_column(String(255), nullable=True)
    updated_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


def make_engine(url: str) -> Engine:
    if url == "sqlite://":
        # An in-memory SQLite database exists per connection; StaticPool shares one
        # connection so every session (and thread) sees the same tables. Used by tests.
        return create_engine(url, connect_args={"check_same_thread": False}, poolclass=StaticPool)
    if url.startswith("sqlite:///"):
        Path(url.removeprefix("sqlite:///")).parent.mkdir(parents=True, exist_ok=True)
        return create_engine(url, connect_args={"check_same_thread": False})
    # pool_pre_ping: check a pooled connection is alive before using it, so a database
    # restart does not surface as an error on the next request.
    return create_engine(url, pool_pre_ping=True)


def make_session_factory(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(bind=engine, expire_on_commit=False)


def session_scope(factory: sessionmaker[Session]) -> Iterator[Session]:
    """One session per request; FastAPI closes it when the request ends."""
    with factory() as session:
        yield session
