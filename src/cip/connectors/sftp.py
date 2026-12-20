"""SFTP file connector: list a remote directory, download matching files, parse CSV.

Connection `config` shape:

    {
      "host": "localhost",
      "port": 2222,
      "username": "cip",
      "remote_dir": "/upload",
      "file_glob": "*.csv",
      "files": [
        {"name": "customers.csv", "entity_type": "customers", "id_field": "id"}
      ]
    }

The password is *not* stored in config. M4 will load it from an encrypted secret.
Until then, `CIP_SFTP_PASSWORD` (or a per-connection env var named in config as
`password_env`) supplies it for local demos.

Tests inject `client` so they do not need a real SFTP server. An optional
integration test talks to the Compose `sftp` service when `CIP_SFTP_HOST` is set.
"""

from __future__ import annotations

import fnmatch
import os
from collections.abc import Iterator
from typing import Any, Protocol

from pydantic import BaseModel, Field

from cip.connectors.base import ConnectorError, RawRecord
from cip.connectors.csv_file import infer_entity_type, parse_csv_bytes

ENTITY_TYPES = ("customers", "orders", "transactions")


class SftpFileSpec(BaseModel):
    name: str
    entity_type: str
    id_field: str = "id"


class SftpConfig(BaseModel):
    host: str
    port: int = 22
    username: str
    remote_dir: str = "."
    file_glob: str = "*.csv"
    password_env: str = "CIP_SFTP_PASSWORD"
    files: list[SftpFileSpec] = Field(default_factory=list)


class SftpClient(Protocol):
    def listdir(self, path: str) -> list[str]: ...
    def read_bytes(self, path: str) -> bytes: ...
    def close(self) -> None: ...


class ParamikoSftpClient:
    def __init__(self, config: SftpConfig, password: str) -> None:
        import paramiko

        self._transport = paramiko.Transport((config.host, config.port))
        self._transport.connect(username=config.username, password=password)
        sftp = paramiko.SFTPClient.from_transport(self._transport)
        if sftp is None:
            self._transport.close()
            raise ConnectorError("could not open SFTP session")
        self._sftp = sftp

    def listdir(self, path: str) -> list[str]:
        return list(self._sftp.listdir(path))

    def read_bytes(self, path: str) -> bytes:
        with self._sftp.open(path, "rb") as handle:
            return handle.read()

    def close(self) -> None:
        self._sftp.close()
        self._transport.close()


class SftpConnector:
    def __init__(
        self,
        config: dict[str, Any],
        *,
        client: SftpClient | None = None,
        password: str | None = None,
    ) -> None:
        self.config = SftpConfig.model_validate(config)
        self._client = client
        self._password = password

    def fetch(self) -> Iterator[RawRecord]:
        client = self._client or self._connect()
        owns = self._client is None
        try:
            names = client.listdir(self.config.remote_dir)
            specs = {spec.name: spec for spec in self.config.files}
            for name in sorted(names):
                if not fnmatch.fnmatch(name, self.config.file_glob):
                    continue
                spec = specs.get(name)
                entity = spec.entity_type if spec else infer_entity_type(name)
                if entity is None:
                    raise ConnectorError(
                        f"cannot infer entity type from SFTP file {name!r}; "
                        "add it to config.files or name the file customers/orders/transactions"
                    )
                remote_path = f"{self.config.remote_dir.rstrip('/')}/{name}"
                try:
                    data = client.read_bytes(remote_path)
                except OSError as exc:
                    raise ConnectorError(f"failed to read SFTP file {remote_path}: {exc}") from exc
                yield from parse_csv_bytes(
                    data,
                    entity_type=entity,
                    id_field=spec.id_field if spec else "id",
                    filename=name,
                )
        finally:
            if owns:
                client.close()

    def _connect(self) -> SftpClient:
        password = self._password or os.environ.get(self.config.password_env, "")
        if not password:
            raise ConnectorError(
                f"SFTP password env var {self.config.password_env} is not set "
                "(secrets move out of connection config in M4)"
            )
        try:
            return ParamikoSftpClient(self.config, password)
        except Exception as exc:
            raise ConnectorError(f"SFTP connection failed: {exc}") from exc
