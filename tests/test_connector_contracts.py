"""Connector contract tests against local servers (HTTP, files, optional SFTP).

These talk to a real TCP HTTP server and, when CIP_SFTP_HOST is set, a real
SFTP daemon. Unit tests in test_connectors.py still cover fakes and errors.
"""

from __future__ import annotations

import json
import os
import socket
import threading
import time
from pathlib import Path

import pytest
import uvicorn

from cip.connectors.csv_file import CsvConnector
from cip.connectors.rest import RestConnector
from cip.connectors.sftp import SftpConnector
from cip.demo.source import create_demo_app
from cip.synthetic.generate import generate_dataset


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


@pytest.fixture
def demo_http_server(tmp_path: Path):
    generate_dataset(tmp_path, seed=42)
    data_path = tmp_path / "acme" / "crm_export.json"
    port = _free_port()
    config = uvicorn.Config(
        create_demo_app(data_path),
        host="127.0.0.1",
        port=port,
        log_level="warning",
    )
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.time() + 5
    while time.time() < deadline:
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.2):
                break
        except OSError:
            time.sleep(0.05)
    else:
        server.should_exit = True
        raise RuntimeError("demo HTTP server did not start")
    try:
        yield f"http://127.0.0.1:{port}", data_path
    finally:
        server.should_exit = True
        thread.join(timeout=5)


def test_rest_contract_against_local_demo_server(demo_http_server):
    base_url, data_path = demo_http_server
    export = json.loads(data_path.read_text(encoding="utf-8"))
    connector = RestConnector(
        {
            "base_url": base_url,
            "page_size": 10,
            "resources": {
                "customers": {"path": "/customers", "id_field": "customerId"},
                "orders": {"path": "/orders", "id_field": "orderId"},
                "transactions": {"path": "/transactions", "id_field": "txnId"},
            },
        },
        sleeper=lambda _s: None,
    )
    records = list(connector.fetch())
    by_entity: dict[str, list[str | None]] = {}
    for record in records:
        by_entity.setdefault(record.entity_type, []).append(record.source_record_id)

    assert by_entity["customers"] == [row["customerId"] for row in export["customers"]]
    assert by_entity["orders"] == [row["orderId"] for row in export["orders"]]
    assert by_entity["transactions"] == [row["txnId"] for row in export["transactions"]]
    assert len(records) == sum(len(export[key]) for key in ("customers", "orders", "transactions"))


def test_csv_contract_reads_generated_globex_files(tmp_path: Path):
    generate_dataset(tmp_path, seed=42)
    globex = tmp_path / "globex"
    connector = CsvConnector(
        {
            "files": [
                {
                    "path": str(globex / "customers.csv"),
                    "entity_type": "customers",
                    "id_field": "cust_id",
                },
                {
                    "path": str(globex / "orders.csv"),
                    "entity_type": "orders",
                    "id_field": "order_id",
                },
                {
                    "path": str(globex / "transactions.csv"),
                    "entity_type": "transactions",
                    "id_field": "payment_id",
                },
            ]
        }
    )
    records = list(connector.fetch())
    assert {r.entity_type for r in records} == {"customers", "orders", "transactions"}
    assert all(r.source_record_id for r in records)
    assert all(isinstance(r.payload, dict) and r.payload for r in records)


def _sftp_available() -> bool:
    host = os.environ.get("CIP_SFTP_HOST", "127.0.0.1")
    port = int(os.environ.get("CIP_SFTP_PORT", "2222"))
    if not os.environ.get("CIP_SFTP_HOST") and not os.environ.get("CIP_SFTP_CONTRACT"):
        # Local default: only run when something is listening, so CI without SFTP skips.
        try:
            with socket.create_connection((host, port), timeout=0.3):
                return True
        except OSError:
            return False
    try:
        with socket.create_connection((host, port), timeout=1):
            return True
    except OSError:
        return False


@pytest.mark.skipif(not _sftp_available(), reason="SFTP server is not reachable")
def test_sftp_contract_against_local_server(tmp_path: Path):
    import paramiko

    host = os.environ.get("CIP_SFTP_HOST", "127.0.0.1")
    port = int(os.environ.get("CIP_SFTP_PORT", "2222"))
    username = os.environ.get("CIP_SFTP_USER", "cip")
    password = os.environ.get("CIP_SFTP_PASSWORD", "cip")
    remote_dir = os.environ.get("CIP_SFTP_DIR", "/upload")
    filename = "contract_customers.csv"
    local = tmp_path / filename
    local.write_text("cust_id,email\nGX9001,contract@example.com\n", encoding="utf-8")

    transport = paramiko.Transport((host, port))
    transport.connect(username=username, password=password)
    sftp = paramiko.SFTPClient.from_transport(transport)
    assert sftp is not None
    remote_path = f"{remote_dir.rstrip('/')}/{filename}"
    uploaded = False
    try:
        try:
            sftp.put(str(local), remote_path)
            uploaded = True
        except OSError:
            # Some local volumes are readable but not writable by the SFTP user.
            names = sftp.listdir(remote_dir)
            if "customers.csv" not in names:
                pytest.skip("SFTP upload directory is not writable and has no fixture CSV")
    finally:
        sftp.close()
        transport.close()

    if uploaded:
        file_glob = "contract_*.csv"
        files = [{"name": filename, "entity_type": "customers", "id_field": "cust_id"}]
        expected_id = "GX9001"
        expected_email = "contract@example.com"
        expected_name = filename
    else:
        file_glob = "customers.csv"
        files = [{"name": "customers.csv", "entity_type": "customers", "id_field": "cust_id"}]
        expected_id = None
        expected_email = None
        expected_name = "customers.csv"

    connector = SftpConnector(
        {
            "host": host,
            "port": port,
            "username": username,
            "remote_dir": remote_dir,
            "file_glob": file_glob,
            "files": files,
        },
        password=password,
    )
    records = list(connector.fetch())
    assert records
    assert all(record.filename == expected_name for record in records)
    if uploaded:
        match = [r for r in records if r.source_record_id == expected_id]
        assert len(match) == 1
        assert match[0].payload["email"] == expected_email
    else:
        assert all(record.entity_type == "customers" for record in records)
        assert all(record.payload for record in records)
