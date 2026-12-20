"""Public webhook receiver. Auth is HMAC, not the tenant API key."""

import json

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from sqlalchemy.orm import Session

from cip.api.deps import get_session
from cip.api.syncs import load_secrets
from cip.audit import write_audit
from cip.db import Connection, ConnectorType
from cip.webhooks import WebhookError, apply_webhook_event, verify_signature

router = APIRouter()


@router.post("/webhooks/{connection_id}")
async def receive_webhook(
    connection_id: int,
    request: Request,
    session: Session = Depends(get_session),
    x_cip_timestamp: str | None = Header(default=None, alias="X-CIP-Timestamp"),
    x_cip_signature: str | None = Header(default=None, alias="X-CIP-Signature"),
) -> dict:
    connection = session.get(Connection, connection_id)
    if connection is None or connection.connector_type != ConnectorType.WEBHOOK.value:
        raise HTTPException(status_code=404, detail="webhook connection not found")
    if not x_cip_timestamp or not x_cip_signature:
        raise HTTPException(status_code=401, detail="missing signature headers")
    secrets = load_secrets(session, request, connection)
    secret = secrets.get("webhook_secret")
    if not secret:
        raise HTTPException(status_code=500, detail="webhook_secret is not configured")
    body = await request.body()
    try:
        verify_signature(
            secret=secret,
            timestamp=x_cip_timestamp,
            signature=x_cip_signature,
            body=body,
        )
        event = json.loads(body.decode("utf-8"))
        if not isinstance(event, dict):
            raise WebhookError("body must be a JSON object")
        result = apply_webhook_event(session, connection, event)
    except WebhookError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
    except json.JSONDecodeError as exc:
        raise HTTPException(status_code=400, detail="invalid JSON") from exc
    write_audit(
        session,
        tenant_id=connection.tenant_id,
        actor="webhook",
        action="webhook.receive",
        details=result,
    )
    session.commit()
    return result
