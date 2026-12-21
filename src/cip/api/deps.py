"""FastAPI dependencies: DB session, admin key, tenant API key."""

from collections.abc import Iterator

from fastapi import Depends, Header, HTTPException, Request
from sqlalchemy.orm import Session

from cip.auth import tenant_for_key
from cip.db import Tenant, session_scope
from cip.settings import Settings


def get_session(request: Request) -> Iterator[Session]:
    yield from session_scope(request.app.state.session_factory)


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


def require_admin(
    request: Request,
    x_admin_key: str | None = Header(default=None, alias="X-Admin-Key"),
) -> None:
    expected = request.app.state.settings.admin_key
    if not expected or x_admin_key != expected:
        raise HTTPException(status_code=401, detail="invalid admin key")


def get_current_tenant(
    session: Session = Depends(get_session),
    authorization: str | None = Header(default=None),
) -> Tenant:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(status_code=401, detail="missing bearer token")
    token = authorization.split(" ", 1)[1].strip()
    tenant = tenant_for_key(session, token)
    if tenant is None:
        raise HTTPException(status_code=401, detail="invalid api key")
    return tenant
