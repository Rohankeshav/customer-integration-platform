"""API keys: generate, hash, look up.

The plaintext key is returned once when a tenant is created and is never stored.
The database keeps sha256(key). Same pattern as P2: API keys are high-entropy
random strings, so a fast hash is appropriate.
"""

from __future__ import annotations

import hashlib
import secrets

from sqlalchemy import select
from sqlalchemy.orm import Session

from cip.db import ApiKey, Tenant

KEY_PREFIX = "cip_"


def generate_api_key() -> str:
    return KEY_PREFIX + secrets.token_urlsafe(32)


def hash_api_key(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()


def tenant_for_key(session: Session, key: str) -> Tenant | None:
    if not key.startswith(KEY_PREFIX):
        return None
    api_key = session.scalar(select(ApiKey).where(ApiKey.key_hash == hash_api_key(key)))
    if api_key is None or api_key.revoked_at is not None:
        return None
    tenant = session.get(Tenant, api_key.tenant_id)
    if tenant is None or not tenant.is_active:
        return None
    return tenant
