"""Mapping config, map-after-sync, canonical list, quarantine list."""

from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from cip.api.deps import get_session
from cip.db import CanonicalRecord, Connection, MappingConfig, QuarantineRecord
from cip.mapping import MappingError, map_raw_payloads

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


def _connection(session: Session, connection_id: int) -> Connection:
    connection = session.get(Connection, connection_id)
    if connection is None:
        raise HTTPException(status_code=404, detail="connection not found")
    return connection


@router.put("/connections/{connection_id}/mapping", response_model=MappingOut)
def put_mapping(
    connection_id: int, body: MappingBody, session: Session = Depends(get_session)
) -> MappingConfig:
    connection = _connection(session, connection_id)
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
    session.commit()
    session.refresh(mapping)
    return mapping


@router.get("/connections/{connection_id}/mapping", response_model=MappingOut)
def get_mapping(connection_id: int, session: Session = Depends(get_session)) -> MappingConfig:
    _connection(session, connection_id)
    mapping = session.scalar(
        select(MappingConfig).where(MappingConfig.connection_id == connection_id)
    )
    if mapping is None:
        raise HTTPException(status_code=404, detail="mapping not found")
    return mapping


@router.post("/connections/{connection_id}/map", response_model=MapResult)
def map_connection(connection_id: int, session: Session = Depends(get_session)) -> MapResult:
    connection = _connection(session, connection_id)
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
    session.commit()
    return MapResult(**counts)


@router.get("/connections/{connection_id}/canonical", response_model=list[CanonicalOut])
def list_canonical(
    connection_id: int, session: Session = Depends(get_session)
) -> list[CanonicalRecord]:
    _connection(session, connection_id)
    return list(
        session.scalars(
            select(CanonicalRecord)
            .where(CanonicalRecord.connection_id == connection_id)
            .order_by(CanonicalRecord.id)
        )
    )


@router.get("/connections/{connection_id}/quarantine", response_model=list[QuarantineOut])
def list_quarantine(
    connection_id: int, session: Session = Depends(get_session)
) -> list[QuarantineRecord]:
    _connection(session, connection_id)
    return list(
        session.scalars(
            select(QuarantineRecord)
            .where(QuarantineRecord.connection_id == connection_id)
            .order_by(QuarantineRecord.id)
        )
    )
