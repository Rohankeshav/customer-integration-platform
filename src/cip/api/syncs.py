"""Manual syncs, CSV uploads, and raw-payload listing. Tenant-scoped."""

from pathlib import Path

from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile
from sqlalchemy import select
from sqlalchemy.orm import Session

from cip.api.deps import get_current_tenant, get_session
from cip.api.schemas import RawPayloadOut, SyncRunOut
from cip.audit import write_audit
from cip.db import Connection, ConnectionSecret, ConnectorType, RawPayload, SyncRun, Tenant
from cip.ingest import run_sync
from cip.secrets import SecretError, decrypt_secrets

router = APIRouter()

UPLOAD_ROOT = Path("data/uploads")


def connection_for_tenant(session: Session, connection_id: int, tenant: Tenant) -> Connection:
    connection = session.get(Connection, connection_id)
    if connection is None or connection.tenant_id != tenant.id:
        raise HTTPException(status_code=404, detail="connection not found")
    return connection


def load_secrets(session: Session, request: Request, connection: Connection) -> dict:
    row = session.scalar(
        select(ConnectionSecret).where(ConnectionSecret.connection_id == connection.id)
    )
    if row is None:
        return {}
    try:
        return decrypt_secrets(request.app.state.settings.secret_key, row.ciphertext)
    except SecretError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@router.post("/connections/{connection_id}/sync", response_model=SyncRunOut)
def sync_connection(
    connection_id: int,
    request: Request,
    session: Session = Depends(get_session),
    tenant: Tenant = Depends(get_current_tenant),
) -> SyncRun:
    connection = connection_for_tenant(session, connection_id, tenant)
    secrets = load_secrets(session, request, connection)
    run = run_sync(session, connection, secrets=secrets)
    write_audit(
        session,
        tenant_id=tenant.id,
        actor=f"tenant:{tenant.slug}",
        action="sync.manual",
        details={"connection_id": connection_id, "run_id": run.id, "status": run.status},
    )
    session.commit()
    session.refresh(run)
    return run


@router.post("/connections/{connection_id}/uploads", response_model=SyncRunOut)
async def upload_csv(
    connection_id: int,
    session: Session = Depends(get_session),
    tenant: Tenant = Depends(get_current_tenant),
    files: list[UploadFile] = File(...),
) -> SyncRun:
    connection = connection_for_tenant(session, connection_id, tenant)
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
    write_audit(
        session,
        tenant_id=tenant.id,
        actor=f"tenant:{tenant.slug}",
        action="sync.upload",
        details={"connection_id": connection_id, "run_id": run.id, "status": run.status},
    )
    session.commit()
    session.refresh(run)
    return run


@router.get("/sync-runs/{run_id}", response_model=SyncRunOut)
def get_sync_run(
    run_id: int,
    session: Session = Depends(get_session),
    tenant: Tenant = Depends(get_current_tenant),
) -> SyncRun:
    run = session.get(SyncRun, run_id)
    if run is None or run.tenant_id != tenant.id:
        raise HTTPException(status_code=404, detail="sync run not found")
    return run


@router.get("/connections/{connection_id}/sync-runs", response_model=list[SyncRunOut])
def list_sync_runs(
    connection_id: int,
    session: Session = Depends(get_session),
    tenant: Tenant = Depends(get_current_tenant),
) -> list[SyncRun]:
    connection_for_tenant(session, connection_id, tenant)
    return list(
        session.scalars(
            select(SyncRun)
            .where(SyncRun.connection_id == connection_id, SyncRun.tenant_id == tenant.id)
            .order_by(SyncRun.id.desc())
        )
    )


@router.get("/connections/{connection_id}/raw-payloads", response_model=list[RawPayloadOut])
def list_raw_payloads(
    connection_id: int,
    session: Session = Depends(get_session),
    tenant: Tenant = Depends(get_current_tenant),
    limit: int = 100,
) -> list[RawPayload]:
    connection_for_tenant(session, connection_id, tenant)
    limit = max(1, min(limit, 500))
    return list(
        session.scalars(
            select(RawPayload)
            .where(RawPayload.connection_id == connection_id, RawPayload.tenant_id == tenant.id)
            .order_by(RawPayload.id)
            .limit(limit)
        )
    )


@router.get("/audit-logs")
def list_audit_logs(
    session: Session = Depends(get_session),
    tenant: Tenant = Depends(get_current_tenant),
    limit: int = 100,
) -> list[dict]:
    from cip.db import AuditLog

    limit = max(1, min(limit, 500))
    rows = session.scalars(
        select(AuditLog)
        .where(AuditLog.tenant_id == tenant.id)
        .order_by(AuditLog.id.desc())
        .limit(limit)
    )
    return [
        {
            "id": row.id,
            "actor": row.actor,
            "action": row.action,
            "details": row.details,
            "created_at": row.created_at.isoformat() if row.created_at else None,
        }
        for row in rows
    ]
