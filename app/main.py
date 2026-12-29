"""The FastAPI application: routes, error handling, wiring."""

from __future__ import annotations

from fastapi import Depends, FastAPI, Header, Request, Response, status
from fastapi.responses import JSONResponse, RedirectResponse

from .config import Settings
from .db import connect
import hashlib

from .models import (
    CreateLinkRequest,
    ErrorResponse,
    LinkResponse,
    PublicLinkResponse,
    StatsResponse,
)
from .security import RateLimiter, require_api_key
from .store import CodeTaken, LinkExpired, LinkNotFound, LinkStore


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings.from_env()
    app = FastAPI(
        title="shortlink-api",
        version="1.0.0",
        description=(
            "A small URL shortener with API-key protected writes, per-IP rate limiting, "
            "expiring links and click analytics."
        ),
    )

    conn = connect(settings.database_path)
    store = LinkStore(conn)
    limiter = RateLimiter(limit=settings.creates_per_hour, window_seconds=3600)

    def rate_limit_identity(request: Request, api_key: str | None) -> str:
        """Who the limit applies to.

        An authenticated caller is limited by its API key, not by an address it
        can change. Anonymous callers fall back to the client address, which is
        read from X-Forwarded-For only when a proxy count is configured - a
        header the caller controls must never decide its own limit.
        """
        if api_key:
            return "key:" + hashlib.sha256(api_key.encode("utf-8")).hexdigest()[:16]
        peer = request.client.host if request.client else "unknown"
        if settings.trusted_proxy_hops > 0:
            forwarded = request.headers.get("x-forwarded-for", "")
            hops = [part.strip() for part in forwarded.split(",") if part.strip()]
            if len(hops) >= settings.trusted_proxy_hops:
                peer = hops[-settings.trusted_proxy_hops]
        return "ip:" + peer
    api_key_dependency = require_api_key(settings)

    app.state.settings = settings
    app.state.store = store
    app.state.limiter = limiter

    # -- error mapping -----------------------------------------------------
    @app.exception_handler(LinkNotFound)
    async def _not_found(_: Request, exc: LinkNotFound) -> JSONResponse:
        return JSONResponse(status_code=404, content={"detail": f"no link with code '{exc.args[0]}'"})

    @app.exception_handler(LinkExpired)
    async def _expired(_: Request, exc: LinkExpired) -> JSONResponse:
        return JSONResponse(status_code=410, content={"detail": f"link '{exc.args[0]}' has expired"})

    @app.exception_handler(CodeTaken)
    async def _taken(_: Request, exc: CodeTaken) -> JSONResponse:
        return JSONResponse(status_code=409, content={"detail": str(exc)})

    # -- routes ------------------------------------------------------------
    @app.get("/health", tags=["meta"])
    async def health() -> dict[str, object]:
        return {"status": "ok", "links": len(store.list_recent(limit=1000))}

    @app.post(
        "/api/links",
        response_model=LinkResponse,
        status_code=status.HTTP_201_CREATED,
        dependencies=[Depends(api_key_dependency)],
        responses={401: {"model": ErrorResponse}, 409: {"model": ErrorResponse}, 429: {"model": ErrorResponse}},
        tags=["links"],
    )
    async def create_link(payload: CreateLinkRequest, request: Request,
                          x_api_key: str | None = Header(default=None)) -> JSONResponse:
        allowed, retry_after = limiter.check(rate_limit_identity(request, x_api_key))
        if not allowed:
            return JSONResponse(
                status_code=429,
                content={"detail": "too many links created from this address, slow down"},
                headers={"Retry-After": str(int(retry_after) + 1)},
            )

        expires = payload.expires_in_days or settings.default_expiry_days
        link = store.create(
            target=payload.url,
            code=payload.custom_code,
            expires_in_days=expires,
            note=payload.note,
        )
        return JSONResponse(status_code=201, content=link.as_dict(settings.base_url))

    @app.get(
        "/api/links",
        response_model=list[LinkResponse],
        dependencies=[Depends(api_key_dependency)],
        tags=["links"],
    )
    async def list_links(limit: int = 20) -> list[dict[str, object]]:
        limit = max(1, min(limit, 100))
        return [link.as_dict(settings.base_url) for link in store.list_recent(limit)]

    @app.get(
        "/api/links/{code}",
        response_model=LinkResponse,
        dependencies=[Depends(api_key_dependency)],
        responses={401: {"model": ErrorResponse}, 404: {"model": ErrorResponse}},
        tags=["links"],
    )
    async def get_link(code: str) -> dict[str, object]:
        """Full metadata, including the note and the target: owner only."""
        return store.get(code).as_dict(settings.base_url)

    @app.get(
        "/api/public/links/{code}",
        response_model=PublicLinkResponse,
        responses={404: {"model": ErrorResponse}},
        tags=["public"],
    )
    async def public_link(code: str) -> dict[str, object]:
        """The limited public view: no target, no note, no timestamps beyond expiry."""
        link = store.get(code)
        active = True
        if link.expires_at:
            from datetime import datetime, timezone

            expires = datetime.fromisoformat(link.expires_at.replace("Z", "+00:00"))
            active = expires > datetime.now(timezone.utc)
        return {
            "code": link.code,
            "short_url": f"{settings.base_url}/{link.code}",
            "active": active,
            "expires_at": link.expires_at,
        }

    @app.delete(
        "/api/links/{code}",
        status_code=status.HTTP_204_NO_CONTENT,
        dependencies=[Depends(api_key_dependency)],
        responses={404: {"model": ErrorResponse}},
        tags=["links"],
    )
    async def delete_link(code: str) -> Response:
        store.delete(code)
        # 204 means "no body", and some FastAPI versions reject a returned
        # value here, so return an explicit empty Response.
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    @app.get(
        "/api/links/{code}/stats",
        response_model=StatsResponse,
        dependencies=[Depends(api_key_dependency)],
        responses={401: {"model": ErrorResponse}, 404: {"model": ErrorResponse}},
        tags=["analytics"],
    )
    async def link_stats(code: str) -> dict[str, object]:
        return store.stats(code)

    @app.get("/{code}", include_in_schema=False)
    async def follow(code: str, request: Request) -> RedirectResponse:
        link = store.get_or_expire(code)
        store.record_click(
            link,
            referrer=request.headers.get("referer"),
            user_agent=request.headers.get("user-agent"),
        )
        return RedirectResponse(url=link.target, status_code=status.HTTP_307_TEMPORARY_REDIRECT)

    return app


app = create_app()
