"""Shared fixtures. Tests default to in-memory SQLite; set TEST_DATABASE_URL for Postgres."""

import pytest
from sqlalchemy.orm import Session, sessionmaker

from cip.db import make_engine, make_session_factory


@pytest.fixture
def sqlite_engine():
    engine = make_engine("sqlite://")
    yield engine
    engine.dispose()


@pytest.fixture
def session_factory(sqlite_engine) -> sessionmaker[Session]:
    return make_session_factory(sqlite_engine)
