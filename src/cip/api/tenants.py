"""Tenant and connection CRUD with admin bootstrap and tenant API keys."""

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from cip.api.deps import get_current_tenant, get_session, require_admin
from cip.api.schemas import ConnectionCreate, ConnectionOut, TenantCreate, TenantOut
from cip.audit import write_audit
from cip.auth import generate_api_key, hash_api_key
from cip.db import ApiKey, Connection, ConnectionSecret, ConnectorType, Tenant
from cip.secrets import SecretError, encrypt_secrets

router = APIRouter()

CONNECTOR_TYPES = {item.value for item in ConnectorType}


class TenantCreated(TenantOut):
    api_key: str


class SecretBody(BaseModel):
    secrets: dict[str, Any]


def _owned_tenant(slug: str, tenant: Tenant) -> None:
    if tenant.slug != slug:
        raise HTTPException(status_code=404, detail="tenant not found")


@router.post("/tenants", response_model=TenantCreated, status_code=201)
def create_tenant(
    body: TenantCreate,
    session: Session = Depends(get_session),
    _: None = Depends(require_admin),
) -> TenantCreated:
    existing = session.scalar(select(Tenant).where(Tenant.slug == body.slug))
    if existing is not None:
        raise HTTPException(status_code=409, detail=f"tenant slug {body.slug!r} already exists")
    tenant = Tenant(slug=body.slug, name=body.name, notes=body.notes)
    session.add(tenant)
    session.flush()
    api_key = generate_api_key()
    session.add(ApiKey(tenant_id=tenant.id, key_hash=hash_api_key(api_key)))
    write_audit(
        session,
        tenant_id=tenant.id,
        actor="admin",
        action="tenant.create",
        details={"slug": tenant.slug},
    )
    session.commit()
    session.refresh(tenant)
    return TenantCreated(
        id=tenant.id,
        slug=tenant.slug,
        name=tenant.name,
        notes=tenant.notes,
        is_active=tenant.is_active,
        api_key=api_key,
    )


@router.get("/tenants", response_model=list[TenantOut])
def list_tenants(
    session: Session = Depends(get_session),
    _: None = Depends(require_admin),
) -> list[Tenant]:
    return list(session.scalars(select(Tenant).order_by(Tenant.id)))


@router.get("/tenants/{slug}", response_model=TenantOut)
def get_tenant(
    slug: str,
    tenant: Tenant = Depends(get_current_tenant),
) -> Tenant:
    _owned_tenant(slug, tenant)
    return tenant


@router.post("/tenants/{slug}/connections", response_model=ConnectionOut, status_code=201)
def create_connection(
    slug: str,
    body: ConnectionCreate,
    session: Session = Depends(get_session),
    tenant: Tenant = Depends(get_current_tenant),
) -> Connection:
    _owned_tenant(slug, tenant)
    if body.connector_type not in CONNECTOR_TYPES:
        raise HTTPException(
            status_code=422,
            detail=f"connector_type must be one of {sorted(CONNECTOR_TYPES)}",
        )
    connection = Connection(
        tenant_id=tenant.id,
        name=body.name,
        connector_type=body.connector_type,
        config=body.config,
    )
    session.add(connection)
    session.flush()
    write_audit(
        session,
        tenant_id=tenant.id,
        actor=f"tenant:{tenant.slug}",
        action="connection.create",
        details={"connection_id": connection.id, "type": connection.connector_type},
    )
    session.commit()
    session.refresh(connection)
    return connection


@router.get("/tenants/{slug}/connections", response_model=list[ConnectionOut])
def list_connections(
    slug: str,
    session: Session = Depends(get_session),
    tenant: Tenant = Depends(get_current_tenant),
) -> list[Connection]:
    _owned_tenant(slug, tenant)
    return list(
        session.scalars(
            select(Connection).where(Connection.tenant_id == tenant.id).order_by(Connection.id)
        )
    )


@router.put("/connections/{connection_id}/secrets")
def put_secrets(
    connection_id: int,
    body: SecretBody,
    request: Request,
    session: Session = Depends(get_session),
    tenant: Tenant = Depends(get_current_tenant),
) -> dict[str, str]:
    connection = session.get(Connection, connection_id)
    if connection is None or connection.tenant_id != tenant.id:
        raise HTTPException(status_code=404, detail="connection not found")
    try:
        ciphertext = encrypt_secrets(request.app.state.settings.secret_key, body.secrets)
    except SecretError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    row = session.scalar(
        select(ConnectionSecret).where(ConnectionSecret.connection_id == connection_id)
    )
    if row is None:
        session.add(
            ConnectionSecret(
                tenant_id=tenant.id, connection_id=connection_id, ciphertext=ciphertext
            )
        )
    else:
        row.ciphertext = ciphertext
    write_audit(
        session,
        tenant_id=tenant.id,
        actor=f"tenant:{tenant.slug}",
        action="connection.secrets.update",
        details={"connection_id": connection_id},
    )
    session.commit()
    return {"status": "stored"}
