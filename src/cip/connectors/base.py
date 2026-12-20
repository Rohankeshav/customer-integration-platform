"""Shared connector types.

A connector's only job is to pull records from one source and return them as
`RawRecord`s. It does not map fields or validate the canonical schema; that is M3.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any, Protocol


class ConnectorError(Exception):
    """The source could not be read. The sync run is marked failed with this message."""


@dataclass(frozen=True)
class RawRecord:
    """One record as it arrived from the source, before any mapping."""

    entity_type: str
    payload: dict[str, Any]
    source_record_id: str | None = None
    filename: str | None = None


class Connector(Protocol):
    """Pull every available record from one connection."""

    def fetch(self) -> Iterator[RawRecord]:
        """Yield raw records. Raise ConnectorError if the source cannot be read."""
        ...
