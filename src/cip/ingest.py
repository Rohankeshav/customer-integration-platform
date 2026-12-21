"""Run a connector and store every raw record against a sync run.

M2 stops here: records are fetched and saved, not mapped. M3 reads `raw_payloads`
and writes canonical rows or quarantine entries.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from cip.connectors.base import ConnectorError
from cip.connectors.factory import build_connector
from cip.db import Connection, ConnectionStatus, RawPayload, SyncCursor, SyncRun, SyncRunStatus


def payload_sha256(payload: dict[str, Any]) -> str:
    encoded = json.dumps(payload, sort_keys=True, default=str, separators=(",", ":"))
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def run_sync(
    session: Session,
    connection: Connection,
    *,
    uploaded: dict[str, bytes] | None = None,
    rest_client: Any = None,
    sftp_client: Any = None,
    sleeper: Any = None,
    trigger: str = "manual",
    secrets: dict[str, Any] | None = None,
) -> SyncRun:
    run = SyncRun(
        tenant_id=connection.tenant_id,
        connection_id=connection.id,
        status=SyncRunStatus.RUNNING.value,
        trigger=trigger,
        records_fetched=0,
    )
    session.add(run)
    session.flush()

    try:
        cursor_row = session.scalar(
            select(SyncCursor).where(SyncCursor.connection_id == connection.id)
        )
        original_config = connection.config
        if cursor_row and cursor_row.cursor:
            connection.config = {**(connection.config or {}), "start_cursor": cursor_row.cursor}
        connector = build_connector(
            connection,
            uploaded=uploaded,
            rest_client=rest_client,
            sftp_client=sftp_client,
            sleeper=sleeper,
            secrets=secrets,
        )
        connection.config = original_config
        count = 0
        for record in connector.fetch():
            session.add(
                RawPayload(
                    tenant_id=connection.tenant_id,
                    connection_id=connection.id,
                    sync_run_id=run.id,
                    entity_type=record.entity_type,
                    source_record_id=record.source_record_id,
                    payload=record.payload,
                    content_sha256=payload_sha256(record.payload),
                    filename=record.filename,
                )
            )
            count += 1
        run.records_fetched = count
        run.status = SyncRunStatus.SUCCEEDED.value
        connection.status = ConnectionStatus.ACTIVE.value
        last_cursor = getattr(connector, "last_cursor", None)
        if last_cursor:
            row = session.scalar(
                select(SyncCursor).where(SyncCursor.connection_id == connection.id)
            )
            if row is None:
                session.add(
                    SyncCursor(
                        tenant_id=connection.tenant_id,
                        connection_id=connection.id,
                        cursor=str(last_cursor),
                    )
                )
            else:
                row.cursor = str(last_cursor)
    except ConnectorError as exc:
        run.status = SyncRunStatus.FAILED.value
        run.error_message = str(exc)
        connection.status = ConnectionStatus.ERROR.value
    except Exception as exc:
        run.status = SyncRunStatus.FAILED.value
        run.error_message = f"unexpected error: {exc}"
        connection.status = ConnectionStatus.ERROR.value
        run.finished_at = dt.datetime.now(dt.UTC)
        session.flush()
        raise
    run.finished_at = dt.datetime.now(dt.UTC)
    session.flush()
    return run
