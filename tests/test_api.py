"""Minimal API smoke tests for the M1 skeleton."""

from fastapi.testclient import TestClient

from cip.api.app import create_app
from cip.db import Base, make_engine, make_session_factory


def test_health_ok():
    engine = make_engine("sqlite://")
    Base.metadata.create_all(engine)
    app = create_app(session_factory=make_session_factory(engine))
    client = TestClient(app)
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
