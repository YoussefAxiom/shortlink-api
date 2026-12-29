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


API_KEY_MIN_LENGTH = 8
API_KEY_MAX_LENGTH = 256


def _well_formed(key: str | None) -> bool:
    """Shape check only: length bounds and no whitespace or control characters."""
    if not key:
        return False
    if not API_KEY_MIN_LENGTH <= len(key) <= API_KEY_MAX_LENGTH:
        return False
    return all(33 <= ord(ch) <= 126 for ch in key)


def _constant_time_equal(left: str, right: str) -> bool:
    """compare_digest, guarded for the non-ASCII case it refuses to handle."""
    try:
        return secrets.compare_digest(left.encode("utf-8"), right.encode("utf-8"))
    except (TypeError, ValueError):
        return False


def require_api_key(settings: Settings):
    """Build a dependency that checks the X-API-Key header."""

    async def dependency(x_api_key: str | None = Security(api_key_header)) -> None:
        if not settings.api_key:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="this server has no SHORTLINK_API_KEY configured, so writes are disabled",
            )
        # Reject malformed input before comparing, so a wrong key never reaches
        # the comparison and a missing key cannot be told apart from a wrong one.
        if not _well_formed(x_api_key) or not _constant_time_equal(x_api_key, settings.api_key):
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
