"""Append-only audit log for config changes and syncs."""

from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from cip.db import AuditLog


def write_audit(
    session: Session,
    *,
    tenant_id: int | None,
    actor: str,
    action: str,
    details: dict[str, Any] | None = None,
) -> AuditLog:
    row = AuditLog(
        tenant_id=tenant_id,
        actor=actor,
        action=action,
        details=details or {},
    )
    session.add(row)
    session.flush()
    return row
