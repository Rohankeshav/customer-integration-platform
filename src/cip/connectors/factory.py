"""Build the connector for a connection row."""

from __future__ import annotations

from typing import Any

from cip.connectors.base import Connector, ConnectorError
from cip.connectors.csv_file import CsvConnector
from cip.connectors.rest import RestConnector
from cip.connectors.sftp import SftpConnector
from cip.db import Connection, ConnectorType


def build_connector(
    connection: Connection,
    *,
    uploaded: dict[str, bytes] | None = None,
    rest_client: Any = None,
    sftp_client: Any = None,
    sleeper: Any = None,
) -> Connector:
    kind = connection.connector_type
    config = connection.config or {}
    if kind == ConnectorType.REST.value:
        return RestConnector(config, client=rest_client, sleeper=sleeper)
    if kind == ConnectorType.CSV.value:
        return CsvConnector(config, uploaded=uploaded)
    if kind == ConnectorType.SFTP.value:
        return SftpConnector(config, client=sftp_client)
    if kind == ConnectorType.WEBHOOK.value:
        raise ConnectorError("webhook connections receive pushes; they are handled in M5")
    raise ConnectorError(f"unknown connector_type {kind!r}")
