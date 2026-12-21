"""Signed webhook verification and idempotent ingest.

Signature scheme:
  X-CIP-Timestamp: unix seconds
  X-CIP-Signature: hex HMAC-SHA256(secret, f"{timestamp}.{body}")

Reject if the timestamp is more than `max_skew_seconds` from now (replay window).
The shared secret lives in connection secrets as `webhook_secret`.
"""

from __future__ import annotations

import hashlib
import hmac
import time
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from cip.db import Connection, ProcessedEvent, RawPayload, SyncRun, SyncRunStatus
from cip.ingest import payload_sha256


class WebhookError(Exception):
    def __init__(self, message: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.status_code = status_code


def sign_payload(secret: str, timestamp: str, body: bytes) -> str:
    message = timestamp.encode("utf-8") + b"." + body
    return hmac.new(secret.encode("utf-8"), message, hashlib.sha256).hexdigest()


def verify_signature(
    *,
    secret: str,
    timestamp: str,
    signature: str,
    body: bytes,
    max_skew_seconds: int = 300,
    now: float | None = None,
) -> None:
    try:
        ts = int(timestamp)
    except ValueError as exc:
        raise WebhookError("invalid timestamp") from exc
    current = int(now if now is not None else time.time())
    if abs(current - ts) > max_skew_seconds:
        raise WebhookError("timestamp outside allowed skew", status_code=401)
    expected = sign_payload(secret, timestamp, body)
    if not hmac.compare_digest(expected, signature):
        raise WebhookError("invalid signature", status_code=401)


def apply_webhook_event(
    session: Session,
    connection: Connection,
    event: dict[str, Any],
) -> dict[str, Any]:
    event_id = str(event.get("event_id") or "").strip()
    if not event_id:
        raise WebhookError("event_id is required")
    entity_type = event.get("entity_type")
    record = event.get("record")
    if entity_type not in {"customers", "orders", "transactions"}:
        raise WebhookError("entity_type must be customers, orders, or transactions")
    if not isinstance(record, dict):
        raise WebhookError("record must be an object")

    existing = session.scalar(
        select(ProcessedEvent).where(
            ProcessedEvent.connection_id == connection.id,
            ProcessedEvent.event_id == event_id,
        )
    )
    if existing is not None:
        return {"status": "duplicate", "event_id": event_id}

    run = SyncRun(
        tenant_id=connection.tenant_id,
        connection_id=connection.id,
        status=SyncRunStatus.SUCCEEDED.value,
        trigger="webhook",
        records_fetched=1,
    )
    session.add(run)
    session.flush()
    source_id = record.get("id") or record.get("external_id")
    session.add(
        RawPayload(
            tenant_id=connection.tenant_id,
            connection_id=connection.id,
            sync_run_id=run.id,
            entity_type=entity_type,
            source_record_id=str(source_id) if source_id is not None else None,
            payload=record,
            content_sha256=payload_sha256(record),
        )
    )
    session.add(
        ProcessedEvent(
            tenant_id=connection.tenant_id,
            connection_id=connection.id,
            event_id=event_id,
        )
    )
    try:
        session.flush()
    except IntegrityError:
        session.rollback()
        return {"status": "duplicate", "event_id": event_id}
    return {"status": "accepted", "event_id": event_id, "sync_run_id": run.id}
