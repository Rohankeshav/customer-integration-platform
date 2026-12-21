"""Tenant and connection CRUD. Auth and tenant isolation land in M4."""

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from cip.api.deps import get_session
from cip.api.schemas import ConnectionCreate, ConnectionOut, TenantCreate, TenantOut
from cip.db import Connection, ConnectorType, Tenant

router = APIRouter()

CONNECTOR_TYPES = {item.value for item in ConnectorType}


@router.post("/tenants", response_model=TenantOut, status_code=201)
def create_tenant(body: TenantCreate, session: Session = Depends(get_session)) -> Tenant:
    existing = session.scalar(select(Tenant).where(Tenant.slug == body.slug))
    if existing is not None:
        raise HTTPException(status_code=409, detail=f"tenant slug {body.slug!r} already exists")
    tenant = Tenant(slug=body.slug, name=body.name, notes=body.notes)
    session.add(tenant)
    session.commit()
    session.refresh(tenant)
    return tenant


@router.get("/tenants", response_model=list[TenantOut])
def list_tenants(session: Session = Depends(get_session)) -> list[Tenant]:
    return list(session.scalars(select(Tenant).order_by(Tenant.id)))


@router.get("/tenants/{slug}", response_model=TenantOut)
def get_tenant(slug: str, session: Session = Depends(get_session)) -> Tenant:
    tenant = session.scalar(select(Tenant).where(Tenant.slug == slug))
    if tenant is None:
        raise HTTPException(status_code=404, detail="tenant not found")
    return tenant


@router.post("/tenants/{slug}/connections", response_model=ConnectionOut, status_code=201)
def create_connection(
    slug: str, body: ConnectionCreate, session: Session = Depends(get_session)
) -> Connection:
    tenant = session.scalar(select(Tenant).where(Tenant.slug == slug))
    if tenant is None:
        raise HTTPException(status_code=404, detail="tenant not found")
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
    session.commit()
    session.refresh(connection)
    return connection


@router.get("/tenants/{slug}/connections", response_model=list[ConnectionOut])
def list_connections(slug: str, session: Session = Depends(get_session)) -> list[Connection]:
    tenant = session.scalar(select(Tenant).where(Tenant.slug == slug))
    if tenant is None:
        raise HTTPException(status_code=404, detail="tenant not found")
    return list(
        session.scalars(
            select(Connection).where(Connection.tenant_id == tenant.id).order_by(Connection.id)
        )
    )
