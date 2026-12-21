"""Shared fixtures. Tests default to in-memory SQLite; set TEST_DATABASE_URL for Postgres."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from cip.api.app import create_app
from cip.db import Base, make_engine, make_session_factory
from cip.settings import Settings

TEST_ADMIN_KEY = "test-admin"
TEST_SECRET_KEY = "9C_X2YOs0Ou-kr5K-Gb-ZumkPJ77uK1iIv9tPcuIH7A="


def make_api_client() -> TestClient:
    engine = make_engine("sqlite://")
    Base.metadata.create_all(engine)
    settings = Settings(admin_key=TEST_ADMIN_KEY, secret_key=TEST_SECRET_KEY)
    app = create_app(settings=settings, session_factory=make_session_factory(engine))
    return TestClient(app)


def create_tenant(client: TestClient, slug: str, name: str) -> str:
    response = client.post(
        "/tenants",
        json={"slug": slug, "name": name},
        headers={"X-Admin-Key": TEST_ADMIN_KEY},
    )
    assert response.status_code == 201, response.text
    return response.json()["api_key"]


def auth_header(api_key: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {api_key}"}


@pytest.fixture
def sqlite_engine():
    engine = make_engine("sqlite://")
    yield engine
    engine.dispose()


@pytest.fixture
def session_factory(sqlite_engine) -> sessionmaker[Session]:
    return make_session_factory(sqlite_engine)
