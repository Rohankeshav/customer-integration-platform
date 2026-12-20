"""Source connectors. Every connector implements the same `fetch` interface."""

from cip.connectors.base import Connector, ConnectorError, RawRecord
from cip.connectors.factory import build_connector

__all__ = ["Connector", "ConnectorError", "RawRecord", "build_connector"]
