"""Request and response bodies for the M2 HTTP API."""

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class TenantCreate(BaseModel):
    slug: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=255)
    notes: str | None = None


class TenantOut(BaseModel):
    id: int
    slug: str
    name: str
    notes: str | None
    is_active: bool

    model_config = {"from_attributes": True}


class ConnectionCreate(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    connector_type: str
    config: dict[str, Any] = Field(default_factory=dict)


class ConnectionOut(BaseModel):
    id: int
    tenant_id: int
    name: str
    connector_type: str
    status: str
    config: dict[str, Any]

    model_config = {"from_attributes": True}


class SyncRunOut(BaseModel):
    id: int
    tenant_id: int
    connection_id: int
    status: str
    trigger: str
    records_fetched: int
    error_message: str | None
    started_at: datetime
    finished_at: datetime | None

    model_config = {"from_attributes": True}


class RawPayloadOut(BaseModel):
    id: int
    entity_type: str
    source_record_id: str | None
    payload: dict[str, Any]
    content_sha256: str
    filename: str | None

    model_config = {"from_attributes": True}
