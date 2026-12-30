"""Hardening tests: response headers, unbounded paths, stored metadata size.

Each one fails on the code before the change and passes after it.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app

API_KEY = "test-key"
HEADERS = {"X-API-Key": API_KEY}


def make_client(base_url: str = "http://short.test") -> TestClient:
    settings = Settings(
        database_path=":memory:",
        base_url=base_url,
        api_key=API_KEY,
        creates_per_hour=100,
        default_expiry_days=None,
        trusted_proxy_hops=0,
    )
    return TestClient(create_app(settings))


@pytest.fixture()
def client() -> TestClient:
    return make_client()


def test_json_answers_are_not_sniffed_or_framed(client: TestClient) -> None:
    response = client.get("/health")
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"
    assert response.headers["referrer-policy"] == "strict-origin-when-cross-origin"


def test_the_redirect_carries_the_same_headers(client: TestClient) -> None:
    client.post("/api/links", json={"url": "https://example.com/x", "custom_code": "hdr1"}, headers=HEADERS)
    response = client.get("/hdr1", follow_redirects=False)
    assert response.status_code == 307
    assert response.headers["x-content-type-options"] == "nosniff"
    # the destination learns the origin of the short link, not the code path
    assert response.headers["referrer-policy"] == "strict-origin-when-cross-origin"


def test_hsts_only_when_the_service_is_on_tls() -> None:
    plain = make_client("http://short.test").get("/health")
    assert "strict-transport-security" not in plain.headers
    secure = make_client("https://short.test").get("/health")
    assert secure.headers["strict-transport-security"] == "max-age=31536000"


def test_an_absurdly_long_code_is_not_a_link(client: TestClient) -> None:
    code = "a" * 5000
    response = client.get("/" + code)
    assert response.status_code == 404
    # the whole path is not echoed back to the caller
    assert code not in response.text


def test_a_long_code_is_rejected_on_the_private_routes_too(client: TestClient) -> None:
    code = "b" * 5000
    for path in (f"/api/links/{code}", f"/api/links/{code}/stats", f"/api/public/links/{code}"):
        assert client.get(path, headers=HEADERS).status_code == 404


def test_a_stored_referrer_is_capped_like_the_user_agent(client: TestClient) -> None:
    client.post("/api/links", json={"url": "https://example.com/y", "custom_code": "ref1"}, headers=HEADERS)
    client.get(
        "/ref1",
        follow_redirects=False,
        headers={"referer": "https://example.com/" + "z" * 5000, "user-agent": "u" * 5000},
    )
    row = client.app.state.store.conn.execute(
        "SELECT referrer, user_agent FROM clicks"
    ).fetchone()
    assert len(row["referrer"]) == 300
    assert len(row["user_agent"]) == 300
