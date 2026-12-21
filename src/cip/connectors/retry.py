"""HTTP retries with exponential backoff and jitter.

Same idea as P2's job retries: a failed attempt waits a random delay between 0 and
`min(cap, base * 2^(attempt-1))`. Jitter stops a burst of clients from retrying in
lockstep after a shared outage.

Retryable: transport errors, HTTP 429, and HTTP 5xx.
Not retryable: other 4xx (the request itself is wrong; retrying will not help).
`Retry-After` on a 429 is honoured when it is an integer number of seconds.
"""

from __future__ import annotations

import random
import time
from collections.abc import Callable

import httpx

BASE_SECONDS = 0.5
CAP_SECONDS = 8.0
DEFAULT_MAX_ATTEMPTS = 5


def retry_delay_seconds(
    attempts: int,
    *,
    base: float = BASE_SECONDS,
    cap: float = CAP_SECONDS,
    rng: random.Random | None = None,
) -> float:
    """Seconds to wait after `attempts` have been started. `attempts` is at least 1."""
    if attempts < 1:
        raise ValueError("attempts must be at least 1")
    ceiling = min(cap, base * (2 ** (attempts - 1)))
    source = rng if rng is not None else random
    return source.uniform(0, ceiling)


def _retry_after_seconds(response: httpx.Response) -> float | None:
    raw = response.headers.get("Retry-After")
    if raw is None:
        return None
    try:
        return max(0.0, float(raw))
    except ValueError:
        return None


def request_with_retries(
    client: httpx.Client,
    method: str,
    url: str,
    *,
    max_attempts: int = DEFAULT_MAX_ATTEMPTS,
    sleeper: Callable[[float], None] = time.sleep,
    rng: random.Random | None = None,
    **kwargs,
) -> httpx.Response:
    """Perform one HTTP request, retrying transient failures.

    `sleeper` is injectable so tests do not wait on real backoff.
    """
    if max_attempts < 1:
        raise ValueError("max_attempts must be at least 1")

    last_error: Exception | None = None
    for attempt in range(1, max_attempts + 1):
        try:
            response = client.request(method, url, **kwargs)
        except httpx.TransportError as exc:
            last_error = exc
            if attempt == max_attempts:
                raise
            sleeper(retry_delay_seconds(attempt, rng=rng))
            continue

        retryable = response.status_code == 429 or response.status_code >= 500
        if retryable and attempt < max_attempts:
            delay = _retry_after_seconds(response)
            if delay is None:
                delay = retry_delay_seconds(attempt, rng=rng)
            sleeper(delay)
            continue
        return response

    if last_error is not None:
        raise last_error
    raise RuntimeError("request_with_retries exhausted attempts without a response")
