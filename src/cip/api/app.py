"""The HTTP API skeleton.

    uv run cip-api            # http://127.0.0.1:8000, interactive docs at /docs

Endpoints in M1:
    GET  /health      liveness check for Docker / load balancers
"""

from fastapi import FastAPI
from sqlalchemy.orm import Session, sessionmaker

from cip.db import make_engine, make_session_factory
from cip.settings import Settings


def create_app(
    settings: Settings | None = None,
    session_factory: sessionmaker[Session] | None = None,
) -> FastAPI:
    """Build the app. Tests pass an in-memory database via session_factory."""
    settings = settings or Settings.from_env()
    app = FastAPI(
        title="cip",
        description="Multi-tenant customer data integration platform.",
        version="0.1.0",
    )
    app.state.settings = settings
    app.state.session_factory = session_factory or make_session_factory(
        make_engine(settings.database_url)
    )

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    return app


def main() -> None:
    import uvicorn

    settings = Settings.from_env()
    uvicorn.run(
        "cip.api.app:create_app",
        factory=True,
        host=settings.host,
        port=settings.port,
    )
