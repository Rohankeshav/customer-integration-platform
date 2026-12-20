"""Encrypt connection secrets at rest with Fernet (AES-128-CBC + HMAC).

`CIP_SECRET_KEY` is a Fernet key. Secrets are a small JSON object, for example
`{"sftp_password": "...", "headers": {"Authorization": "Bearer ..."}}`.
They never go into `connections.config`.
"""

from __future__ import annotations

import json
from typing import Any

from cryptography.fernet import Fernet, InvalidToken


class SecretError(Exception):
    pass


def _fernet(secret_key: str) -> Fernet:
    if not secret_key:
        raise SecretError("CIP_SECRET_KEY is not set")
    try:
        return Fernet(secret_key.encode() if isinstance(secret_key, str) else secret_key)
    except Exception as exc:
        raise SecretError("CIP_SECRET_KEY is not a valid Fernet key") from exc


def encrypt_secrets(secret_key: str, payload: dict[str, Any]) -> str:
    token = _fernet(secret_key).encrypt(json.dumps(payload, sort_keys=True).encode("utf-8"))
    return token.decode("ascii")


def decrypt_secrets(secret_key: str, token: str) -> dict[str, Any]:
    try:
        raw = _fernet(secret_key).decrypt(token.encode("ascii"))
    except InvalidToken as exc:
        raise SecretError("could not decrypt connection secrets") from exc
    data = json.loads(raw.decode("utf-8"))
    if not isinstance(data, dict):
        raise SecretError("decrypted secrets must be a JSON object")
    return data
