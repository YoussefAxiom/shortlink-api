"""Runtime settings, read from the environment."""

from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    database_path: str = "links.db"
    base_url: str = "http://localhost:8000"
    api_key: str = ""
    creates_per_hour: int = 30
    default_expiry_days: int | None = None
    # How many reverse proxies in front of the app may be trusted when reading
    # X-Forwarded-For. 0 means "trust nothing": the socket peer address is used.
    # Render sits behind one proxy, so a deployment there sets 1.
    trusted_proxy_hops: int = 0
    # Clicks older than this are deleted on startup, and expired links older
    # than this too. 0 disables the purge.
    retention_days: int = 90
    # Browser origins allowed to call the API across origins. Empty means no CORS
    # headers at all. "*" is rejected: the API authenticates with an API key.
    cors_origins: tuple[str, ...] = ()

    @classmethod
    def from_env(cls) -> "Settings":
        expiry = os.environ.get("SHORTLINK_DEFAULT_EXPIRY_DAYS", "").strip()
        cors = tuple(
            origin.strip().rstrip("/")
            for origin in os.environ.get("SHORTLINK_CORS_ORIGINS", "").split(",")
            if origin.strip()
        )
        if "*" in cors:
            raise ValueError("SHORTLINK_CORS_ORIGINS must list explicit origins, not '*'")
        return cls(
            database_path=os.environ.get("SHORTLINK_DB", "links.db"),
            base_url=os.environ.get("SHORTLINK_BASE_URL", "http://localhost:8000").rstrip("/"),
            api_key=os.environ.get("SHORTLINK_API_KEY", ""),
            creates_per_hour=int(os.environ.get("SHORTLINK_CREATES_PER_HOUR", "30")),
            trusted_proxy_hops=int(os.environ.get("SHORTLINK_TRUSTED_PROXY_HOPS", "0")),
            retention_days=int(os.environ.get("SHORTLINK_RETENTION_DAYS", "90")),
            default_expiry_days=int(expiry) if expiry.isdigit() else None,
            cors_origins=cors,
        )
