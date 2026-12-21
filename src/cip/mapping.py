"""Apply a declarative mapping config and validate against the canonical schema.

Config shape (per connection):

    {
      "customers": {
        "external_id": "customerId",
        "email": "emailAddress",
        "full_name": {"source": "fullName"},
        "status": {
          "source": "accountStatus",
          "value_map": {"Active": "active", "A": "active", "I": "inactive"}
        }
      },
      "orders": { ... },
      "transactions": { ... }
    }

A field value may be a source column name (string) or an object with:
  - source: column name
  - value_map: replace source values before canonical validation
  - transform: named transform (`last_comma_first`)
  - default: used when the source value is missing or blank

Canonical validators (dates, money, email, status allow-lists) run after mapping.
Failures become quarantine rows with the Pydantic error text as the reason.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from cip.canonical import CanonicalCustomer, CanonicalOrder, CanonicalTransaction
from cip.db import CanonicalRecord, MappingConfig, QuarantineRecord, RawPayload

ENTITY_MODELS: dict[str, type[BaseModel]] = {
    "customers": CanonicalCustomer,
    "orders": CanonicalOrder,
    "transactions": CanonicalTransaction,
}


class MappingError(Exception):
    """The mapping config itself is unusable (missing entity map, unknown transform)."""


def _as_spec(value: Any) -> dict[str, Any]:
    if isinstance(value, str):
        return {"source": value}
    if isinstance(value, dict) and "source" in value:
        return value
    raise MappingError(f"field mapping must be a source name or object, got {value!r}")


def _transform(name: str, value: Any) -> Any:
    if name == "last_comma_first":
        if value is None:
            return None
        text = str(value).strip()
        if "," not in text:
            return text
        last, first = [part.strip() for part in text.split(",", 1)]
        return f"{first} {last}".strip()
    if name == "eu_money":
        # "EUR 1.234,56" -> "1234.56" so the canonical money parser can read it.
        if value is None:
            return None
        text = str(value).strip()
        for prefix in ("EUR", "€"):
            if text.upper().startswith(prefix) or text.startswith(prefix):
                text = text[len(prefix) :].strip()
                break
        if "," in text and "." in text:
            text = text.replace(".", "").replace(",", ".")
        elif "," in text:
            text = text.replace(",", ".")
        return text
    raise MappingError(f"unknown transform {name!r}")


def map_payload(entity_type: str, payload: dict[str, Any], entity_map: dict[str, Any]) -> dict:
    mapped: dict[str, Any] = {}
    for canonical_field, raw_spec in entity_map.items():
        spec = _as_spec(raw_spec)
        source = spec["source"]
        value = payload.get(source)
        if value is None or (isinstance(value, str) and value.strip() == ""):
            value = spec.get("default")
        value_map = spec.get("value_map") or {}
        if value is not None and str(value) in value_map:
            value = value_map[str(value)]
        transform = spec.get("transform")
        if transform:
            value = _transform(transform, value)
        mapped[canonical_field] = value
    return mapped


def validate_mapped(entity_type: str, mapped: dict[str, Any]) -> dict[str, Any]:
    model = ENTITY_MODELS.get(entity_type)
    if model is None:
        raise MappingError(f"unknown entity_type {entity_type!r}")
    record = model.model_validate(mapped)
    return record.model_dump(mode="json")


def format_validation_error(exc: ValidationError) -> str:
    parts = []
    for err in exc.errors():
        loc = ".".join(str(item) for item in err["loc"]) or "record"
        parts.append(f"{loc}: {err['msg']}")
    return "; ".join(parts)


def map_raw_payloads(
    session: Session,
    *,
    tenant_id: int,
    connection_id: int,
    mapping: MappingConfig,
    payloads: list[RawPayload] | None = None,
) -> dict[str, int]:
    """Map raw payloads for a connection. Returns counts of accepted and quarantined."""
    if payloads is None:
        payloads = list(
            session.scalars(
                select(RawPayload)
                .where(RawPayload.connection_id == connection_id)
                .order_by(RawPayload.id)
            )
        )

    accepted = 0
    quarantined = 0
    seen: set[tuple[str, str]] = set()

    for raw in payloads:
        entity_map = (mapping.config or {}).get(raw.entity_type)
        if not entity_map:
            session.add(
                QuarantineRecord(
                    tenant_id=tenant_id,
                    connection_id=connection_id,
                    raw_payload_id=raw.id,
                    entity_type=raw.entity_type,
                    reason=f"no mapping configured for entity_type {raw.entity_type!r}",
                )
            )
            quarantined += 1
            continue
        try:
            mapped = map_payload(raw.entity_type, raw.payload, entity_map)
            data = validate_mapped(raw.entity_type, mapped)
        except (MappingError, ValidationError, ValueError) as exc:
            reason = (
                format_validation_error(exc) if isinstance(exc, ValidationError) else str(exc)
            )
            session.add(
                QuarantineRecord(
                    tenant_id=tenant_id,
                    connection_id=connection_id,
                    raw_payload_id=raw.id,
                    entity_type=raw.entity_type,
                    reason=reason,
                )
            )
            quarantined += 1
            continue

        external_id = str(data["external_id"])
        key = (raw.entity_type, external_id)
        if key in seen:
            session.add(
                QuarantineRecord(
                    tenant_id=tenant_id,
                    connection_id=connection_id,
                    raw_payload_id=raw.id,
                    entity_type=raw.entity_type,
                    reason=f"duplicate external_id {external_id!r} in this mapping batch",
                )
            )
            quarantined += 1
            continue
        seen.add(key)

        existing = session.scalar(
            select(CanonicalRecord).where(
                CanonicalRecord.tenant_id == tenant_id,
                CanonicalRecord.entity_type == raw.entity_type,
                CanonicalRecord.external_id == external_id,
            )
        )
        if existing is None:
            session.add(
                CanonicalRecord(
                    tenant_id=tenant_id,
                    connection_id=connection_id,
                    raw_payload_id=raw.id,
                    entity_type=raw.entity_type,
                    external_id=external_id,
                    data=data,
                )
            )
        else:
            existing.data = data
            existing.raw_payload_id = raw.id
            existing.connection_id = connection_id
        accepted += 1

    session.flush()
    return {"accepted": accepted, "quarantined": quarantined}
