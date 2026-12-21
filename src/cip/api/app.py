"""The HTTP API.

    uv run cip-api            # http://127.0.0.1:8000, interactive docs at /docs

Endpoints in M2:
    GET  /health
    POST /tenants
    GET  /tenants
    POST /tenants/{slug}/connections
    POST /connections/{id}/sync
    POST /connections/{id}/uploads
    GET  /connections/{id}/raw-payloads
"""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.orm import Session, sessionmaker

from cip.api.mappings import router as mappings_router
from cip.api.syncs import router as syncs_router
from cip.api.tenants import router as tenants_router
from cip.api.webhooks import router as webhooks_router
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
        version="0.7.0",
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.state.settings = settings
    app.state.session_factory = session_factory or make_session_factory(
        make_engine(settings.database_url)
    )
    app.include_router(tenants_router)
    app.include_router(syncs_router)
    app.include_router(mappings_router)
    app.include_router(webhooks_router)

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
