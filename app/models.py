"""Request and response schemas. Pydantic does the validation work."""

from __future__ import annotations

import re
from urllib.parse import urlparse

from pydantic import BaseModel, ConfigDict, Field, field_validator

CODE_PATTERN = re.compile(r"^[A-Za-z0-9_-]{3,32}$")
RESERVED = {"api", "docs", "redoc", "openapi.json", "health", "admin", "static", "favicon.ico"}


class CreateLinkRequest(BaseModel):
    # A typo'd field name must be an error, not a silently dropped intent: a caller who
    # sends "code" or "expires_at" would otherwise get a random permanent link and a 201.
    model_config = ConfigDict(extra="forbid")

    url: str = Field(..., min_length=4, max_length=2048, examples=["https://codeforces.com/problemset"])
    custom_code: str | None = Field(
        default=None, min_length=3, max_length=32, examples=["cf-problems"]
    )
    expires_in_days: int | None = Field(default=None, ge=1, le=3650)
    note: str | None = Field(default=None, max_length=200)

    @field_validator("url")
    @classmethod
    def only_http_urls(cls, value: str) -> str:
        """Validate and normalise before the value is ever stored or redirected to.

        Normalisation: trimmed, scheme and host lower-cased, default port
        dropped, empty path turned into "/". The query string and the fragment are
        preserved: a short link to an anchor must land on the anchor.
        """
        value = value.strip()
        parsed = urlparse(value)
        if parsed.scheme not in {"http", "https"}:
            raise ValueError("url must start with http:// or https://")
        host = (parsed.hostname or "").lower()
        if not host or "." not in host:
            raise ValueError("url must include a domain")
        if parsed.username or parsed.password:
            raise ValueError("url must not embed credentials")
        port = parsed.port
        netloc = host
        if port and not ((parsed.scheme == "http" and port == 80) or (parsed.scheme == "https" and port == 443)):
            netloc = f"{host}:{port}"
        path = parsed.path or "/"
        return parsed._replace(scheme=parsed.scheme.lower(), netloc=netloc, path=path).geturl()

    @field_validator("custom_code")
    @classmethod
    def code_is_safe(cls, value: str | None) -> str | None:
        if value is None:
            return None
        if not CODE_PATTERN.fullmatch(value):
            raise ValueError("custom_code may only contain letters, digits, '-' and '_' (3-32 chars)")
        if value.lower() in RESERVED:
            raise ValueError(f"'{value}' is reserved")
        return value


class LinkResponse(BaseModel):
    code: str
    short_url: str
    target: str
    created_at: str
    expires_at: str | None = None
    note: str | None = None


class DayCount(BaseModel):
    day: str
    clicks: int


class ReferrerCount(BaseModel):
    source: str
    clicks: int


class PublicLinkResponse(BaseModel):
    """The only link information anyone on the internet may see.

    No target, no note, no creation time. An expired link is not described
    here at all: it answers 410, the same as everywhere else.
    """

    code: str
    short_url: str
    expires_at: str | None = None


class StatsResponse(BaseModel):
    code: str
    target: str
    total_clicks: int
    clicks_by_day: list[DayCount]
    top_referrers: list[ReferrerCount]


class ErrorResponse(BaseModel):
    detail: str
