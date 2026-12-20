"""Mapping config, map-after-sync, canonical list, quarantine list."""

from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from cip.api.deps import get_current_tenant, get_session
from cip.api.syncs import connection_for_tenant
from cip.audit import write_audit
from cip.db import CanonicalRecord, MappingConfig, QuarantineRecord, RawPayload, Tenant
from cip.mapping import MappingError, map_payload, map_raw_payloads, validate_mapped

router = APIRouter()


class MappingBody(BaseModel):
    config: dict[str, Any] = Field(default_factory=dict)


class MappingOut(BaseModel):
    id: int
    tenant_id: int
    connection_id: int
    config: dict[str, Any]

    model_config = {"from_attributes": True}


class MapResult(BaseModel):
    accepted: int
    quarantined: int


class CanonicalOut(BaseModel):
    id: int
    entity_type: str
    external_id: str
    data: dict[str, Any]

    model_config = {"from_attributes": True}


class QuarantineOut(BaseModel):
    id: int
    raw_payload_id: int
    entity_type: str
    reason: str
    status: str

    model_config = {"from_attributes": True}


class PreviewBody(BaseModel):
    entity_type: str
    payload: dict[str, Any]
    config: dict[str, Any] | None = None


class PreviewOut(BaseModel):
    ok: bool
    mapped: dict[str, Any] | None = None
    error: str | None = None


@router.put("/connections/{connection_id}/mapping", response_model=MappingOut)
def put_mapping(
    connection_id: int,
    body: MappingBody,
    session: Session = Depends(get_session),
    tenant: Tenant = Depends(get_current_tenant),
) -> MappingConfig:
    connection = connection_for_tenant(session, connection_id, tenant)
    mapping = session.scalar(
        select(MappingConfig).where(MappingConfig.connection_id == connection_id)
    )
    if mapping is None:
        mapping = MappingConfig(
            tenant_id=connection.tenant_id,
            connection_id=connection.id,
            config=body.config,
        )
        session.add(mapping)
    else:
        mapping.config = body.config
    write_audit(
        session,
        tenant_id=tenant.id,
        actor=f"tenant:{tenant.slug}",
        action="mapping.update",
        details={"connection_id": connection_id},
    )
    session.commit()
    session.refresh(mapping)
    return mapping


@router.get("/connections/{connection_id}/mapping", response_model=MappingOut)
def get_mapping(
    connection_id: int,
    session: Session = Depends(get_session),
    tenant: Tenant = Depends(get_current_tenant),
) -> MappingConfig:
    connection_for_tenant(session, connection_id, tenant)
    mapping = session.scalar(
        select(MappingConfig).where(MappingConfig.connection_id == connection_id)
    )
    if mapping is None:
        raise HTTPException(status_code=404, detail="mapping not found")
    return mapping


@router.post("/connections/{connection_id}/map", response_model=MapResult)
def map_connection(
    connection_id: int,
    session: Session = Depends(get_session),
    tenant: Tenant = Depends(get_current_tenant),
) -> MapResult:
    connection = connection_for_tenant(session, connection_id, tenant)
    mapping = session.scalar(
        select(MappingConfig).where(MappingConfig.connection_id == connection_id)
    )
    if mapping is None:
        raise HTTPException(status_code=404, detail="mapping not found")
    try:
        counts = map_raw_payloads(
            session,
            tenant_id=connection.tenant_id,
            connection_id=connection.id,
            mapping=mapping,
        )
    except MappingError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    write_audit(
        session,
        tenant_id=tenant.id,
        actor=f"tenant:{tenant.slug}",
        action="mapping.run",
        details={"connection_id": connection_id, **counts},
    )
    session.commit()
    return MapResult(**counts)


@router.get("/connections/{connection_id}/canonical", response_model=list[CanonicalOut])
def list_canonical(
    connection_id: int,
    session: Session = Depends(get_session),
    tenant: Tenant = Depends(get_current_tenant),
) -> list[CanonicalRecord]:
    connection_for_tenant(session, connection_id, tenant)
    return list(
        session.scalars(
            select(CanonicalRecord)
            .where(
                CanonicalRecord.connection_id == connection_id,
                CanonicalRecord.tenant_id == tenant.id,
            )
            .order_by(CanonicalRecord.id)
        )
    )


@router.get("/connections/{connection_id}/quarantine", response_model=list[QuarantineOut])
def list_quarantine(
    connection_id: int,
    session: Session = Depends(get_session),
    tenant: Tenant = Depends(get_current_tenant),
) -> list[QuarantineRecord]:
    connection_for_tenant(session, connection_id, tenant)
    return list(
        session.scalars(
            select(QuarantineRecord)
            .where(
                QuarantineRecord.connection_id == connection_id,
                QuarantineRecord.tenant_id == tenant.id,
            )
            .order_by(QuarantineRecord.id)
        )
    )


@router.post("/connections/{connection_id}/mapping/preview", response_model=PreviewOut)
def preview_mapping(
    connection_id: int,
    body: PreviewBody,
    session: Session = Depends(get_session),
    tenant: Tenant = Depends(get_current_tenant),
) -> PreviewOut:
    connection_for_tenant(session, connection_id, tenant)
    mapping = session.scalar(
        select(MappingConfig).where(MappingConfig.connection_id == connection_id)
    )
    config = body.config if body.config is not None else (mapping.config if mapping else None)
    if not config:
        raise HTTPException(status_code=404, detail="mapping not found")
    entity_map = config.get(body.entity_type)
    if not entity_map:
        return PreviewOut(ok=False, error=f"no mapping for {body.entity_type}")
    try:
        mapped = map_payload(body.entity_type, body.payload, entity_map)
        data = validate_mapped(body.entity_type, mapped)
    except Exception as exc:
        return PreviewOut(ok=False, mapped=None, error=str(exc))
    return PreviewOut(ok=True, mapped=data)


@router.post("/quarantine/{quarantine_id}/reprocess", response_model=MapResult)
def reprocess_quarantine(
    quarantine_id: int,
    session: Session = Depends(get_session),
    tenant: Tenant = Depends(get_current_tenant),
) -> MapResult:
    row = session.get(QuarantineRecord, quarantine_id)
    if row is None or row.tenant_id != tenant.id:
        raise HTTPException(status_code=404, detail="quarantine record not found")
    mapping = session.scalar(
        select(MappingConfig).where(MappingConfig.connection_id == row.connection_id)
    )
    if mapping is None:
        raise HTTPException(status_code=404, detail="mapping not found")
    raw = session.get(RawPayload, row.raw_payload_id)
    if raw is None:
        raise HTTPException(status_code=404, detail="raw payload not found")
    counts = map_raw_payloads(
        session,
        tenant_id=tenant.id,
        connection_id=row.connection_id,
        mapping=mapping,
        payloads=[raw],
    )
    if counts["accepted"]:
        row.status = "resolved"
    write_audit(
        session,
        tenant_id=tenant.id,
        actor=f"tenant:{tenant.slug}",
        action="quarantine.reprocess",
        details={"quarantine_id": quarantine_id, **counts},
    )
    session.commit()
    return MapResult(**counts)
