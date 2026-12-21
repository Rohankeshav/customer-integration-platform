"""REST, CSV and SFTP connectors against fakes / local files."""

from pathlib import Path

import httpx

from cip.connectors.base import ConnectorError
from cip.connectors.csv_file import CsvConnector, parse_csv_bytes
from cip.connectors.rest import RestConnector
from cip.connectors.sftp import SftpConnector


def test_rest_page_pagination_and_ids():
    pages = {
        1: [{"customerId": "A1"}, {"customerId": "A2"}],
        2: [{"customerId": "A3"}],
    }

    def handler(request: httpx.Request) -> httpx.Response:
        page = int(request.url.params.get("page", "1"))
        return httpx.Response(200, json={"items": pages.get(page, [])})

    client = httpx.Client(transport=httpx.MockTransport(handler), base_url="http://demo")
    connector = RestConnector(
        {
            "base_url": "http://demo",
            "page_size": 2,
            "resources": {
                "customers": {"path": "/customers", "id_field": "customerId"},
            },
        },
        client=client,
        sleeper=lambda _s: None,
    )
    records = list(connector.fetch())
    assert [r.source_record_id for r in records] == ["A1", "A2", "A3"]
    assert all(r.entity_type == "customers" for r in records)


def test_rest_cursor_pagination():
    def handler(request: httpx.Request) -> httpx.Response:
        cursor = request.url.params.get("cursor")
        if not cursor:
            return httpx.Response(
                200, json={"items": [{"id": "1"}], "next_cursor": "abc"}
            )
        return httpx.Response(200, json={"items": [{"id": "2"}], "next_cursor": None})

    client = httpx.Client(transport=httpx.MockTransport(handler), base_url="http://demo")
    connector = RestConnector(
        {
            "base_url": "http://demo",
            "resources": {
                "orders": {"path": "/orders", "pagination": "cursor"},
            },
        },
        client=client,
        sleeper=lambda _s: None,
    )
    assert [r.source_record_id for r in connector.fetch()] == ["1", "2"]


def test_csv_parse_and_connector(tmp_path: Path):
    path = tmp_path / "customers.csv"
    path.write_text("cust_id,email\nGX1,a@example.com\nGX2,b@example.com\n", encoding="utf-8")
    records = parse_csv_bytes(
        path.read_bytes(), entity_type="customers", id_field="cust_id", filename="customers.csv"
    )
    assert len(records) == 2
    assert records[0].payload["email"] == "a@example.com"

    connector = CsvConnector(
        {"files": [{"path": str(path), "entity_type": "customers", "id_field": "cust_id"}]}
    )
    fetched = list(connector.fetch())
    assert fetched[0].source_record_id == "GX1"


def test_csv_upload_infers_entity_from_filename():
    connector = CsvConnector(
        {},
        uploaded={"orders.csv": b"id,total\nO1,10\n"},
    )
    records = list(connector.fetch())
    assert records[0].entity_type == "orders"
    assert records[0].source_record_id == "O1"


class FakeSftp:
    def __init__(self, files: dict[str, bytes]) -> None:
        self.files = files

    def listdir(self, path: str) -> list[str]:
        prefix = path.rstrip("/") + "/"
        names = []
        for key in self.files:
            if key.startswith(prefix):
                names.append(key[len(prefix) :])
        return names

    def read_bytes(self, path: str) -> bytes:
        return self.files[path]

    def close(self) -> None:
        return None


def test_sftp_reads_matching_csv_files():
    client = FakeSftp(
        {
            "/upload/customers.csv": b"id,mail\nIN1,x@example.com\n",
            "/upload/readme.txt": b"ignore me",
        }
    )
    connector = SftpConnector(
        {
            "host": "localhost",
            "username": "cip",
            "remote_dir": "/upload",
            "files": [{"name": "customers.csv", "entity_type": "customers", "id_field": "id"}],
        },
        client=client,
    )
    records = list(connector.fetch())
    assert len(records) == 1
    assert records[0].payload["mail"] == "x@example.com"


def test_csv_missing_file_raises():
    connector = CsvConnector(
        {"files": [{"path": "/no/such.csv", "entity_type": "customers"}]}
    )
    try:
        list(connector.fetch())
        raise AssertionError("expected ConnectorError")
    except ConnectorError as exc:
        assert "not found" in str(exc)
