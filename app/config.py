"""Runtime settings, read from the environment."""

from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    database_path: str = "links.db"
    base_url: str = "http://localhost:8000"
    api_key: str = ""
    creates_per_hour: int = 60
    default_expiry_days: int | None = None

    @classmethod
    def from_env(cls) -> "Settings":
        expiry = os.environ.get("SHORTLINK_DEFAULT_EXPIRY_DAYS", "").strip()
        return cls(
            database_path=os.environ.get("SHORTLINK_DB", "links.db"),
            base_url=os.environ.get("SHORTLINK_BASE_URL", "http://localhost:8000").rstrip("/"),
            api_key=os.environ.get("SHORTLINK_API_KEY", ""),
            creates_per_hour=int(os.environ.get("SHORTLINK_CREATES_PER_HOUR", "60")),
            default_expiry_days=int(expiry) if expiry.isdigit() else None,
        )
