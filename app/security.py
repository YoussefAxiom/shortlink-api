"""API key check and a small in-process rate limiter."""

from __future__ import annotations

import secrets
import time
from collections import defaultdict, deque
from typing import Deque

from fastapi import HTTPException, Security, status
from fastapi.security import APIKeyHeader

from .config import Settings


# Declared as a real security scheme so /docs shows an Authorize button and
# the OpenAPI document tells callers which header to send.
api_key_header = APIKeyHeader(
    name="X-API-Key",
    auto_error=False,
    scheme_name="ApiKeyAuth",
    description="Server API key. Required for POST and DELETE.",
)


def require_api_key(settings: Settings):
    """Build a dependency that checks the X-API-Key header."""

    async def dependency(x_api_key: str | None = Security(api_key_header)) -> None:
        if not settings.api_key:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="this server has no SHORTLINK_API_KEY configured, so writes are disabled",
            )
        if not x_api_key or not secrets.compare_digest(x_api_key, settings.api_key):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="missing or wrong X-API-Key",
            )

    return dependency


class RateLimiter:
    """Sliding window: at most `limit` events per `window_seconds` per key.

    In-process on purpose: one small service, one process. A multi-process
    deployment would move this to Redis, and the README says so.
    """

    def __init__(self, limit: int, window_seconds: float = 3600.0, clock=time.monotonic) -> None:
        self.limit = limit
        self.window = window_seconds
        self.clock = clock
        self._events: dict[str, Deque[float]] = defaultdict(deque)

    def check(self, key: str) -> tuple[bool, float]:
        """Returns (allowed, seconds_until_a_slot_frees)."""
        now = self.clock()
        events = self._events[key]
        while events and now - events[0] > self.window:
            events.popleft()
        if len(events) >= self.limit:
            return False, max(0.0, self.window - (now - events[0]))
        events.append(now)
        return True, 0.0

    def reset(self) -> None:
        self._events.clear()
