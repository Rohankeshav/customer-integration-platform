"""A tiny paginated REST source that serves the synthetic Acme JSON export.

    uv run cip-generate-synthetic
    uv run cip-demo-source          # http://127.0.0.1:8001

Query params:
    page, page_size     page pagination (default)
    cursor              if present, treated as the integer offset (cursor mode demo)
    fail_times          on first N requests to a path, return HTTP 500
    rate_limit_times    on first N requests to a path, return HTTP 429 with Retry-After: 0

This is not a real customer system. It exists so the REST connector can be
exercised locally without calling a public API.
"""

from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import JSONResponse

DEFAULT_DATA = Path("data/synthetic/acme/crm_export.json")


def load_export(path: Path) -> dict[str, list[dict]]:
    if not path.is_file():
        raise FileNotFoundError(
            f"{path} is missing. Run `uv run cip-generate-synthetic` first."
        )
    payload = json.loads(path.read_text(encoding="utf-8"))
    return {
        "customers": payload["customers"],
        "orders": payload["orders"],
        "transactions": payload["transactions"],
    }


def create_demo_app(data_path: Path | None = None) -> FastAPI:
    path = data_path or DEFAULT_DATA
    app = FastAPI(title="cip-demo-source", version="0.1.0")
    hits: dict[str, int] = defaultdict(int)

    def records_for(entity: str) -> list[dict]:
        return load_export(path)[entity]

    def maybe_fail(entity: str, fail_times: int, rate_limit_times: int):
        hits[entity] += 1
        n = hits[entity]
        if n <= fail_times:
            raise HTTPException(status_code=500, detail="injected failure")
        if n <= fail_times + rate_limit_times:
            return JSONResponse(
                status_code=429,
                content={"detail": "injected rate limit"},
                headers={"Retry-After": "0"},
            )
        return None

    def paginate(rows: list[dict], page: int, page_size: int, cursor: str | None):
        if cursor is not None:
            try:
                offset = int(cursor)
            except ValueError as exc:
                raise HTTPException(status_code=400, detail="cursor must be an integer") from exc
        else:
            offset = (page - 1) * page_size
        chunk = rows[offset : offset + page_size]
        next_offset = offset + page_size
        next_cursor = str(next_offset) if next_offset < len(rows) else None
        return {
            "items": chunk,
            "page": page,
            "page_size": page_size,
            "next_cursor": next_cursor,
            "total": len(rows),
        }

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    def make_route(entity: str):
        def route(
            page: int = Query(1, ge=1),
            page_size: int = Query(50, ge=1, le=500),
            cursor: str | None = None,
            fail_times: int = Query(0, ge=0),
            rate_limit_times: int = Query(0, ge=0),
        ):
            injected = maybe_fail(entity, fail_times, rate_limit_times)
            if injected is not None:
                return injected
            return paginate(records_for(entity), page, page_size, cursor)

        route.__name__ = f"list_{entity}"
        return route

    for entity in ("customers", "orders", "transactions"):
        app.add_api_route(f"/{entity}", make_route(entity), methods=["GET"])

    return app


def main() -> None:
    import uvicorn

    uvicorn.run(
        "cip.demo.source:create_demo_app",
        factory=True,
        host="127.0.0.1",
        port=8001,
    )
