"""Demo REST source paginates the synthetic Acme export."""

from pathlib import Path

from fastapi.testclient import TestClient

from cip.demo.source import create_demo_app
from cip.synthetic import generate_dataset


def test_demo_source_paginates(tmp_path: Path):
    generate_dataset(tmp_path, seed=42)
    app = create_demo_app(tmp_path / "acme" / "crm_export.json")
    client = TestClient(app)
    first = client.get("/customers", params={"page": 1, "page_size": 10})
    assert first.status_code == 200
    body = first.json()
    assert len(body["items"]) == 10
    assert body["total"] == 41
    second = client.get("/customers", params={"page": 5, "page_size": 10})
    assert len(second.json()["items"]) == 1
