"""CSV connector: parse uploaded files or local paths into raw records.

Connection `config` shape:

    {
      "files": [
        {"path": "data/synthetic/globex/customers.csv", "entity_type": "customers",
         "id_field": "cust_id"}
      ]
    }

An upload stores files under `data/uploads/<connection_id>/` and rewrites `files`
to those paths. The CSV header row becomes the payload keys, unchanged.
"""

from __future__ import annotations

import csv
import io
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from cip.connectors.base import ConnectorError, RawRecord

ENTITY_TYPES = ("customers", "orders", "transactions")


class CsvFileSpec(BaseModel):
    path: str | None = None
    entity_type: str
    id_field: str = "id"
    encoding: str = "utf-8"


class CsvConfig(BaseModel):
    files: list[CsvFileSpec] = Field(default_factory=list)


def parse_csv_bytes(
    data: bytes,
    *,
    entity_type: str,
    id_field: str,
    filename: str | None = None,
    encoding: str = "utf-8",
) -> list[RawRecord]:
    if entity_type not in ENTITY_TYPES:
        raise ConnectorError(f"unknown entity_type {entity_type!r}")
    try:
        text = data.decode(encoding)
    except UnicodeDecodeError as exc:
        raise ConnectorError(f"CSV {filename or '<upload>'} is not valid {encoding}") from exc
    reader = csv.DictReader(io.StringIO(text))
    if reader.fieldnames is None:
        raise ConnectorError(f"CSV {filename or '<upload>'} has no header row")
    records: list[RawRecord] = []
    for row in reader:
        payload = {key: (value if value is not None else "") for key, value in row.items()}
        source_id = payload.get(id_field)
        source_id = str(source_id).strip() if source_id not in (None, "") else None
        records.append(
            RawRecord(
                entity_type=entity_type,
                payload=payload,
                source_record_id=source_id,
                filename=filename,
            )
        )
    return records


def infer_entity_type(filename: str) -> str | None:
    lowered = filename.lower()
    for entity in ENTITY_TYPES:
        if entity in lowered:
            return entity
    return None


class CsvConnector:
    def __init__(
        self,
        config: dict[str, Any],
        *,
        uploaded: dict[str, bytes] | None = None,
    ) -> None:
        self.config = CsvConfig.model_validate(config)
        self.uploaded = uploaded or {}

    def fetch(self) -> Iterator[RawRecord]:
        if self.uploaded:
            for filename, data in self.uploaded.items():
                spec = next(
                    (
                        item
                        for item in self.config.files
                        if item.path and item.path.endswith(filename)
                    ),
                    None,
                )
                entity = spec.entity_type if spec else infer_entity_type(filename)
                if entity is None:
                    raise ConnectorError(
                        f"cannot infer entity type from {filename!r}; "
                        "name the file customers/orders/transactions"
                    )
                id_field = spec.id_field if spec else "id"
                encoding = spec.encoding if spec else "utf-8"
                yield from parse_csv_bytes(
                    data,
                    entity_type=entity,
                    id_field=id_field,
                    filename=filename,
                    encoding=encoding,
                )
            return

        if not self.config.files:
            raise ConnectorError("CSV connection has no files configured and no upload was given")

        for spec in self.config.files:
            if not spec.path:
                raise ConnectorError("CSV file spec is missing path")
            path = Path(spec.path)
            if not path.is_file():
                raise ConnectorError(f"CSV file not found: {path}")
            yield from parse_csv_bytes(
                path.read_bytes(),
                entity_type=spec.entity_type,
                id_field=spec.id_field,
                filename=path.name,
                encoding=spec.encoding,
            )
