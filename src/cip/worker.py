"""Background worker: run due scheduled syncs.

    uv run cip-worker

A connection is scheduled when `config.schedule_seconds` is a positive integer.
The worker loops, finds active connections whose last successful sync is older
than that interval (or never synced), and runs a manual-style sync with trigger
`scheduled`. This is a simple poll loop, not P2's leased job queue: sync volume
here is per-connection and low, so a second queue would add moving parts without
buying much. P2's retry/backoff ideas still live in the REST connector.
"""

from __future__ import annotations

import datetime as dt
import os
import time

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from cip.db import (
    Connection,
    ConnectionSecret,
    ConnectionStatus,
    SyncRun,
    make_engine,
    make_session_factory,
)
from cip.ingest import run_sync
from cip.secrets import decrypt_secrets
from cip.settings import Settings


def _last_success(session: Session, connection_id: int) -> dt.datetime | None:
    run = session.scalar(
        select(SyncRun)
        .where(SyncRun.connection_id == connection_id, SyncRun.status == "succeeded")
        .order_by(SyncRun.id.desc())
    )
    return run.finished_at if run else None


def due_connections(session: Session, now: dt.datetime | None = None) -> list[Connection]:
    now = now or dt.datetime.now(dt.UTC)
    due: list[Connection] = []
    connections = session.scalars(
        select(Connection).where(Connection.status == ConnectionStatus.ACTIVE.value)
    )
    for connection in connections:
        seconds = (connection.config or {}).get("schedule_seconds")
        if not isinstance(seconds, int) or seconds <= 0:
            continue
        last = _last_success(session, connection.id)
        if last is None:
            due.append(connection)
            continue
        if last.tzinfo is None:
            last = last.replace(tzinfo=dt.UTC)
        if (now - last).total_seconds() >= seconds:
            due.append(connection)
    return due


def run_due_syncs(session: Session, secret_key: str) -> int:
    count = 0
    for connection in due_connections(session):
        secrets: dict = {}
        row = session.scalar(
            select(ConnectionSecret).where(ConnectionSecret.connection_id == connection.id)
        )
        if row is not None and secret_key:
            secrets = decrypt_secrets(secret_key, row.ciphertext)
        run_sync(session, connection, secrets=secrets, trigger="scheduled")
        count += 1
    session.commit()
    return count


def main() -> None:
    settings = Settings.from_env()
    factory: sessionmaker[Session] = make_session_factory(make_engine(settings.database_url))
    interval = int(os.environ.get("CIP_WORKER_POLL_SECONDS", "5"))
    while True:
        with factory() as session:
            ran = run_due_syncs(session, settings.secret_key)
            if ran:
                print(f"ran {ran} scheduled sync(s)")
        time.sleep(interval)
