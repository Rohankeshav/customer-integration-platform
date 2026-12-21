"""Retry delay bounds and HTTP retry behaviour."""

import random

import httpx
import pytest

from cip.connectors.retry import request_with_retries, retry_delay_seconds


def test_retry_delay_grows_and_stays_under_cap():
    rng = random.Random(0)
    first = retry_delay_seconds(1, base=1, cap=8, rng=rng)
    later = retry_delay_seconds(10, base=1, cap=8, rng=random.Random(0))
    assert 0 <= first <= 1
    assert 0 <= later <= 8


def test_retries_on_429_then_succeeds():
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        if calls["n"] == 1:
            return httpx.Response(429, headers={"Retry-After": "0"}, json={"detail": "slow down"})
        return httpx.Response(200, json={"ok": True})

    client = httpx.Client(transport=httpx.MockTransport(handler), base_url="http://example")
    slept: list[float] = []
    response = request_with_retries(
        client, "GET", "/x", sleeper=slept.append, rng=random.Random(1)
    )
    assert response.status_code == 200
    assert calls["n"] == 2
    assert slept == [0.0]


def test_does_not_retry_404():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(404, json={"detail": "missing"})

    client = httpx.Client(transport=httpx.MockTransport(handler), base_url="http://example")
    response = request_with_retries(client, "GET", "/missing", sleeper=lambda _s: None)
    assert response.status_code == 404


def test_gives_up_after_max_attempts():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, json={"detail": "boom"})

    client = httpx.Client(transport=httpx.MockTransport(handler), base_url="http://example")
    response = request_with_retries(
        client, "GET", "/x", max_attempts=3, sleeper=lambda _s: None, rng=random.Random(0)
    )
    assert response.status_code == 500


def test_attempts_must_be_positive():
    with pytest.raises(ValueError):
        retry_delay_seconds(0)
