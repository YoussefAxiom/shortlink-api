"""Regression tests for the three defects filed on 29 December 2026 (issues #1-#3).

Each test is written so that it fails on the code before the fix and passes after it.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from unittest.mock import patch

API_KEY = "test-key"
HEADERS = {"X-API-Key": API_KEY}


@pytest.fixture()
def client() -> TestClient:
    settings = Settings(
        database_path=":memory:",
        base_url="http://short.test",
        api_key=API_KEY,
        creates_per_hour=100,
        default_expiry_days=None,
        trusted_proxy_hops=0,
    )
    return TestClient(create_app(settings))


# Issue #1: an unknown field used to be dropped and answered 201.
@pytest.mark.parametrize("extra", [{"code": "typo1"}, {"expires_at": "2030-01-01T00:00:00Z"}])
def test_unknown_field_is_rejected_and_creates_nothing(client: TestClient, extra: dict) -> None:
    payload = {"url": "https://example.com/typo", **extra}
    response = client.post("/api/links", json=payload, headers=HEADERS)
    assert response.status_code == 422, response.text
    assert "extra_forbidden" in response.text or "Extra inputs" in response.text
    # nothing was created behind the rejection
    listing = client.get("/api/links", headers=HEADERS).json()
    assert listing == []


def test_a_known_field_is_still_accepted(client: TestClient) -> None:
    response = client.post(
        "/api/links",
        json={"url": "https://example.com/ok", "custom_code": "known1", "expires_in_days": 2},
        headers=HEADERS,
    )
    assert response.status_code == 201, response.text
    assert response.json()["code"] == "known1"


# Issue #2: the fragment used to be stripped during normalisation.
def test_the_fragment_survives_normalisation(client: TestClient) -> None:
    response = client.post(
        "/api/links",
        json={"url": "https://example.com/p?x=1#frag", "custom_code": "frag1"},
        headers=HEADERS,
    )
    assert response.status_code == 201, response.text
    stored = client.get("/api/links/frag1", headers=HEADERS).json()
    assert stored["target"] == "https://example.com/p?x=1#frag"


def test_a_percent_encoded_fragment_is_preserved(client: TestClient) -> None:
    response = client.post(
        "/api/links",
        json={"url": "https://example.com/p#%D9%85%D8%B5%D8%B1", "custom_code": "frag2"},
        headers=HEADERS,
    )
    assert response.status_code == 201, response.text
    assert client.get("/api/links/frag2", headers=HEADERS).json()["target"].endswith("#%D9%85%D8%B5%D8%B1")


# Issue #3: HEAD used to answer 405 on a self-hosted instance.
def test_head_redirects_like_get_without_counting_a_click(client: TestClient) -> None:
    client.post("/api/links", json={"url": "https://example.com/head", "custom_code": "head1"},
                headers=HEADERS)

    get_response = client.get("/head1", follow_redirects=False)
    head_response = client.head("/head1", follow_redirects=False)

    assert get_response.status_code == 307
    assert head_response.status_code == 307
    assert head_response.headers["location"] == get_response.headers["location"]

    stats = client.get("/api/links/head1/stats", headers=HEADERS).json()
    assert stats["total_clicks"] == 1, "the HEAD check must not be counted as a visit"


def test_head_on_an_unknown_code_is_a_404(client: TestClient) -> None:
    assert client.head("/nothing-here", follow_redirects=False).status_code == 404


# The HEAD fix above opened a regression: the catch-all /{code} route started matching
# HEAD /health, so a monitor checking liveness got a 404 instead of a 200.
def test_head_on_health_still_answers_200(client: TestClient) -> None:
    get_response = client.get("/health")
    head_response = client.head("/health")
    assert get_response.status_code == 200
    assert head_response.status_code == 200
    assert head_response.content == b"", "a HEAD response carries no body"
    assert get_response.json()["status"] == "ok"


# Issue #5: the API sent no CORS headers, so a browser on another origin could not call it.
def cors_client(origins: tuple[str, ...]) -> TestClient:
    settings = Settings(
        database_path=":memory:",
        base_url="http://short.test",
        api_key=API_KEY,
        creates_per_hour=100,
        cors_origins=origins,
    )
    return TestClient(create_app(settings))


def test_preflight_from_an_allowed_origin_returns_cors_headers() -> None:
    client = cors_client(("https://app.example",))
    response = client.options(
        "/api/links",
        headers={
            "Origin": "https://app.example",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "X-API-Key, Content-Type",
        },
    )
    assert response.status_code == 200, response.text
    assert response.headers["access-control-allow-origin"] == "https://app.example"
    methods = {method.strip() for method in response.headers["access-control-allow-methods"].split(",")}
    assert {"GET", "HEAD", "POST", "DELETE"} <= methods
    assert "OPTIONS" not in methods
    allowed_headers = response.headers["access-control-allow-headers"].lower()
    assert "x-api-key" in allowed_headers and "content-type" in allowed_headers
    actual = client.get("/api/links", headers={"Origin": "https://app.example", "X-API-Key": API_KEY})
    assert actual.status_code == 200
    assert actual.headers["access-control-allow-origin"] == "https://app.example"


def test_preflight_from_a_disallowed_origin_gets_no_cors_headers() -> None:
    client = cors_client(("https://app.example",))
    response = client.options(
        "/api/links",
        headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "POST"},
    )
    assert response.status_code == 400
    assert "access-control-allow-origin" not in response.headers
    actual = client.get("/api/links", headers={"Origin": "https://evil.example", "X-API-Key": API_KEY})
    assert actual.status_code == 200
    assert "access-control-allow-origin" not in actual.headers


def test_without_configured_origins_no_cors_headers_are_added(client: TestClient) -> None:
    actual = client.get("/health", headers={"Origin": "https://app.example"})
    assert "access-control-allow-origin" not in actual.headers
    response = client.options(
        "/api/links", headers={"Origin": "https://app.example", "Access-Control-Request-Method": "POST"}
    )
    assert response.status_code == 405


def test_cors_origins_are_read_from_the_environment_and_wildcard_is_rejected() -> None:
    with patch.dict("os.environ", {"SHORTLINK_CORS_ORIGINS": "https://app.example/, http://localhost:5173"}):
        assert Settings.from_env().cors_origins == ("https://app.example", "http://localhost:5173")
    with patch.dict("os.environ", {"SHORTLINK_CORS_ORIGINS": "*"}):
        with pytest.raises(ValueError):
            Settings.from_env()


def test_wildcard_origin_is_not_installed_as_middleware() -> None:
    client = cors_client(("*",))
    response = client.get("/health", headers={"Origin": "https://evil.example"})
    assert "access-control-allow-origin" not in response.headers
