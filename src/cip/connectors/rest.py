"""REST API connector: pagination, rate-limit handling, retries with backoff.

Connection `config` shape:

    {
      "base_url": "http://127.0.0.1:8001",
      "page_size": 50,
      "max_attempts": 5,
      "timeout_seconds": 10,
      "headers": {},
      "resources": {
        "customers": {
          "path": "/customers",
          "items_key": "items",
          "pagination": "page",
          "id_field": "customerId"
        },
        "orders": {"path": "/orders", "id_field": "orderId"},
        "transactions": {"path": "/transactions", "id_field": "txnId"}
      }
    }

`pagination` is `"page"` (default), `"cursor"`, or `"none"`.
Page mode sends `page` and `page_size` and stops when a page is empty or shorter
than `page_size`. Cursor mode reads `next_cursor` from the body and stops when it
is missing or empty.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any, Literal

import httpx
from pydantic import BaseModel, Field

from cip.connectors.base import ConnectorError, RawRecord
from cip.connectors.retry import request_with_retries

ENTITY_TYPES = ("customers", "orders", "transactions")


class RestResource(BaseModel):
    path: str
    items_key: str = "items"
    pagination: Literal["page", "cursor", "none"] = "page"
    page_param: str = "page"
    page_size_param: str = "page_size"
    cursor_param: str = "cursor"
    next_cursor_key: str = "next_cursor"
    id_field: str = "id"


class RestConfig(BaseModel):
    base_url: str
    page_size: int = Field(default=50, ge=1, le=500)
    max_attempts: int = Field(default=5, ge=1, le=10)
    timeout_seconds: float = Field(default=10, gt=0)
    headers: dict[str, str] = Field(default_factory=dict)
    resources: dict[str, RestResource]


def _record_id(payload: dict[str, Any], id_field: str) -> str | None:
    value = payload.get(id_field)
    if value is None:
        return None
    text = str(value).strip()
    return text or None


class RestConnector:
    def __init__(
        self,
        config: dict[str, Any],
        *,
        client: httpx.Client | None = None,
        sleeper=None,
        start_cursor: str | None = None,
    ) -> None:
        self.config = RestConfig.model_validate(config)
        self._client = client
        self._owns_client = client is None
        self._sleeper = sleeper
        self._start_cursor = start_cursor
        self.last_cursor: str | None = start_cursor

    def fetch(self) -> Iterator[RawRecord]:
        client = self._client or httpx.Client(
            base_url=self.config.base_url.rstrip("/"),
            headers=self.config.headers,
            timeout=self.config.timeout_seconds,
        )
        try:
            for entity_type, resource in self.config.resources.items():
                if entity_type not in ENTITY_TYPES:
                    raise ConnectorError(
                        f"unknown resource {entity_type!r}; expected one of {ENTITY_TYPES}"
                    )
                yield from self._fetch_resource(client, entity_type, resource)
        finally:
            if self._owns_client:
                client.close()

    def _fetch_resource(
        self, client: httpx.Client, entity_type: str, resource: RestResource
    ) -> Iterator[RawRecord]:
        if resource.pagination == "none":
            yield from self._page_records(client, entity_type, resource, params={})
            return
        if resource.pagination == "cursor":
            yield from self._fetch_cursor(client, entity_type, resource)
            return
        yield from self._fetch_pages(client, entity_type, resource)

    def _get(self, client: httpx.Client, path: str, params: dict[str, Any]) -> dict[str, Any]:
        kwargs: dict[str, Any] = {"params": params}
        if self._sleeper is not None:
            kwargs["sleeper"] = self._sleeper
        try:
            response = request_with_retries(
                client,
                "GET",
                path,
                max_attempts=self.config.max_attempts,
                **kwargs,
            )
        except httpx.HTTPError as exc:
            raise ConnectorError(f"REST request failed for {path}: {exc}") from exc
        if response.status_code >= 400:
            raise ConnectorError(
                f"REST {path} returned HTTP {response.status_code}: {response.text[:300]}"
            )
        try:
            body = response.json()
        except ValueError as exc:
            raise ConnectorError(f"REST {path} did not return JSON") from exc
        if not isinstance(body, dict):
            raise ConnectorError(f"REST {path} JSON must be an object, got {type(body).__name__}")
        return body

    def _items(self, body: dict[str, Any], resource: RestResource, path: str) -> list[dict]:
        items = body.get(resource.items_key)
        if items is None:
            raise ConnectorError(f"REST {path} response missing {resource.items_key!r}")
        if not isinstance(items, list):
            raise ConnectorError(f"REST {path} {resource.items_key!r} must be a list")
        for item in items:
            if not isinstance(item, dict):
                raise ConnectorError(f"REST {path} items must be objects")
        return items

    def _page_records(
        self,
        client: httpx.Client,
        entity_type: str,
        resource: RestResource,
        params: dict[str, Any],
    ) -> Iterator[RawRecord]:
        body = self._get(client, resource.path, params)
        for item in self._items(body, resource, resource.path):
            yield RawRecord(
                entity_type=entity_type,
                payload=item,
                source_record_id=_record_id(item, resource.id_field),
            )

    def _fetch_pages(
        self, client: httpx.Client, entity_type: str, resource: RestResource
    ) -> Iterator[RawRecord]:
        page = 1
        while True:
            params = {
                resource.page_param: page,
                resource.page_size_param: self.config.page_size,
            }
            body = self._get(client, resource.path, params)
            items = self._items(body, resource, resource.path)
            if not items:
                return
            for item in items:
                yield RawRecord(
                    entity_type=entity_type,
                    payload=item,
                    source_record_id=_record_id(item, resource.id_field),
                )
            if len(items) < self.config.page_size:
                return
            page += 1

    def _fetch_cursor(
        self, client: httpx.Client, entity_type: str, resource: RestResource
    ) -> Iterator[RawRecord]:
        cursor: str | None = self._start_cursor
        seen: set[str] = set()
        while True:
            params: dict[str, Any] = {resource.page_size_param: self.config.page_size}
            if cursor:
                params[resource.cursor_param] = cursor
            body = self._get(client, resource.path, params)
            items = self._items(body, resource, resource.path)
            for item in items:
                yield RawRecord(
                    entity_type=entity_type,
                    payload=item,
                    source_record_id=_record_id(item, resource.id_field),
                )
            next_cursor = body.get(resource.next_cursor_key)
            if not next_cursor:
                return
            next_cursor = str(next_cursor)
            if next_cursor in seen:
                raise ConnectorError(f"REST {resource.path} repeated cursor {next_cursor!r}")
            seen.add(next_cursor)
            cursor = next_cursor
            self.last_cursor = next_cursor
            if not items:
                return
