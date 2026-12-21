"""Manual syncs, CSV uploads, and raw-payload listing."""

from pathlib import Path

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from sqlalchemy import select
from sqlalchemy.orm import Session

from cip.api.deps import get_session
from cip.api.schemas import RawPayloadOut, SyncRunOut
from cip.db import Connection, ConnectorType, RawPayload, SyncRun
from cip.ingest import run_sync

router = APIRouter()

UPLOAD_ROOT = Path("data/uploads")


def _connection(session: Session, connection_id: int) -> Connection:
    connection = session.get(Connection, connection_id)
    if connection is None:
        raise HTTPException(status_code=404, detail="connection not found")
    return connection


@router.post("/connections/{connection_id}/sync", response_model=SyncRunOut)
def sync_connection(connection_id: int, session: Session = Depends(get_session)) -> SyncRun:
    connection = _connection(session, connection_id)
    run = run_sync(session, connection)
    session.commit()
    session.refresh(run)
    return run


@router.post("/connections/{connection_id}/uploads", response_model=SyncRunOut)
async def upload_csv(
    connection_id: int,
    session: Session = Depends(get_session),
    files: list[UploadFile] = File(...),
) -> SyncRun:
    connection = _connection(session, connection_id)
    if connection.connector_type != ConnectorType.CSV.value:
        raise HTTPException(status_code=422, detail="uploads are only for csv connections")
    uploaded: dict[str, bytes] = {}
    dest_dir = UPLOAD_ROOT / str(connection.id)
    dest_dir.mkdir(parents=True, exist_ok=True)
    file_specs = []
    for upload in files:
        name = Path(upload.filename or "upload.csv").name
        data = await upload.read()
        uploaded[name] = data
        (dest_dir / name).write_bytes(data)
        entity = None
        for candidate in ("customers", "orders", "transactions"):
            if candidate in name.lower():
                entity = candidate
                break
        if entity is None:
            raise HTTPException(
                status_code=422,
                detail=f"filename {name!r} must contain customers, orders, or transactions",
            )
        file_specs.append({"path": str(dest_dir / name), "entity_type": entity, "id_field": "id"})
    connection.config = {**(connection.config or {}), "files": file_specs}
    run = run_sync(session, connection, uploaded=uploaded)
    session.commit()
    session.refresh(run)
    return run


@router.get("/sync-runs/{run_id}", response_model=SyncRunOut)
def get_sync_run(run_id: int, session: Session = Depends(get_session)) -> SyncRun:
    run = session.get(SyncRun, run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="sync run not found")
    return run


@router.get("/connections/{connection_id}/sync-runs", response_model=list[SyncRunOut])
def list_sync_runs(connection_id: int, session: Session = Depends(get_session)) -> list[SyncRun]:
    _connection(session, connection_id)
    return list(
        session.scalars(
            select(SyncRun)
            .where(SyncRun.connection_id == connection_id)
            .order_by(SyncRun.id.desc())
        )
    )


@router.get("/connections/{connection_id}/raw-payloads", response_model=list[RawPayloadOut])
def list_raw_payloads(
    connection_id: int,
    session: Session = Depends(get_session),
    limit: int = 100,
) -> list[RawPayload]:
    _connection(session, connection_id)
    limit = max(1, min(limit, 500))
    return list(
        session.scalars(
            select(RawPayload)
            .where(RawPayload.connection_id == connection_id)
            .order_by(RawPayload.id)
            .limit(limit)
        )
    )
