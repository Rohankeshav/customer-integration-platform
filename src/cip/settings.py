"""Service configuration, read from environment variables (12-factor style).

| Variable     | Default (see DEFAULT_DATABASE_URL) | Meaning                 |
|--------------|------------------------------------|-------------------------|
| DATABASE_URL | postgres URL for local Compose     | SQLAlchemy database URL |
| CIP_HOST     | 127.0.0.1                          | API bind host           |
| CIP_PORT     | 8000                               | API bind port           |

DATABASE_URL uses SQLAlchemy's format, e.g. postgresql+psycopg://user:pass@host:5432/db.
SQLite (`sqlite:///data/cip.db` or `sqlite://`) is supported for local runs and fast tests.
"""

import os
from dataclasses import dataclass

DEFAULT_DATABASE_URL = "postgresql+psycopg://cip:cip@localhost:5432/cip"


@dataclass(frozen=True)
class Settings:
    database_url: str = DEFAULT_DATABASE_URL
    host: str = "127.0.0.1"
    port: int = 8000

    @classmethod
    def from_env(cls) -> "Settings":
        return cls(
            database_url=os.environ.get("DATABASE_URL", cls.database_url),
            host=os.environ.get("CIP_HOST", cls.host),
            port=int(os.environ.get("CIP_PORT", cls.port)),
        )
