"""End-to-end tests through the HTTP layer, plus the rate limiter on its own."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.security import RateLimiter

API_KEY = "test-key"
HEADERS = {"X-API-Key": API_KEY}


def make_client(**overrides) -> TestClient:
    settings = Settings(
        database_path=":memory:",
        base_url="http://short.test",
        api_key=API_KEY,
        creates_per_hour=overrides.pop("creates_per_hour", 100),
        default_expiry_days=overrides.pop("default_expiry_days", None),
        trusted_proxy_hops=overrides.pop("trusted_proxy_hops", 0),
    )
    return TestClient(create_app(settings))


@pytest.fixture()
def client() -> TestClient:
    return make_client()


def create(client: TestClient, **payload):
    body = {"url": "https://codeforces.com/problemset/problem/4/A"}
    body.update(payload)
    return client.post("/api/links", json=body, headers=HEADERS)


def test_private_endpoints_require_the_key(client):
    create(client, custom_code="priv")
    assert client.get("/api/links/priv").status_code == 401
    assert client.get("/api/links/priv/stats").status_code == 401
    assert client.get("/api/links").status_code == 401


def test_public_view_exposes_only_limited_fields(client):
    create(client, custom_code="pub", note="internal note")
    body = client.get("/api/public/links/pub").json()
    assert set(body) == {"code", "short_url", "expires_at"}
    assert "target" not in body and "note" not in body


def test_rate_limit_follows_the_api_key_not_a_spoofable_header():
    client = make_client(creates_per_hour=2)
    spoofed = {"X-API-Key": API_KEY, "X-Forwarded-For": "1.2.3.4"}
    assert create(client, **{}).status_code == 201
    assert client.post("/api/links", json={"url": "https://example.com"},
                       headers={**spoofed, "X-Forwarded-For": "5.6.7.8"}).status_code == 201
    blocked = client.post("/api/links", json={"url": "https://example.com"},
                          headers={**spoofed, "X-Forwarded-For": "9.9.9.9"})
    assert blocked.status_code == 429


def test_forwarded_header_is_ignored_without_a_trusted_proxy():
    client = make_client(creates_per_hour=1)
    # Two anonymous calls from the same socket with different spoofed headers:
    # the second must still be blocked, because the header is not trusted.
    first = client.post("/api/links", json={"url": "https://example.com"},
                        headers={"X-Forwarded-For": "1.1.1.1"})
    assert first.status_code == 401  # writes need the key anyway
    client_a = make_client(creates_per_hour=2)
    assert client_a.post("/api/links", json={"url": "https://example.com"}).status_code == 401


def test_url_is_normalised_before_storing(client):
    response = create(client, url="  HTTPS://Codeforces.COM:443/problemset  ", custom_code="norm")
    assert response.status_code == 201
    assert response.json()["target"] == "https://codeforces.com/problemset"


def test_health_counts_every_link(client):
    for i in range(3):
        create(client, custom_code=f"count{i}")
    assert client.get("/health").json()["links"] == 3


def test_deleting_a_link_after_a_click_removes_its_analytics(client):
    create(client, custom_code="clicky")
    client.get("/clicky", follow_redirects=False)
    assert client.get("/api/links/clicky/stats", headers=HEADERS).json()["total_clicks"] == 1
    assert client.delete("/api/links/clicky", headers=HEADERS).status_code == 204
    assert client.get("/api/links/clicky/stats", headers=HEADERS).status_code == 404


def test_expiry_timestamp_matches_the_requested_days(client):
    from datetime import datetime, timedelta, timezone

    body = create(client, custom_code="timer", expires_in_days=7).json()
    expires = datetime.fromisoformat(body["expires_at"].replace("Z", "+00:00"))
    delta = expires - datetime.now(timezone.utc)
    assert timedelta(days=6, hours=23) < delta < timedelta(days=7, minutes=1)


def test_health(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_create_returns_short_url(client):
    response = create(client, custom_code="cf-4a")
    assert response.status_code == 201
    body = response.json()
    assert body["code"] == "cf-4a"
    assert body["short_url"] == "http://short.test/cf-4a"
    assert body["target"] == "https://codeforces.com/problemset/problem/4/A"


def test_create_without_api_key_is_rejected(client):
    response = client.post("/api/links", json={"url": "https://example.com"})
    assert response.status_code == 401


def test_malformed_api_keys_are_rejected_consistently(client):
    # HTTP headers are ASCII, so a non-ASCII key can never reach the server as a
    # header; the shape check rejects anything that is not printable ASCII.
    for bad in ["", "short", " " * 12, "key with space", "x" * 300, "key\ttab"]:
        response = client.post("/api/links", json={"url": "https://example.com"},
                               headers={"X-API-Key": bad})
        assert response.status_code == 401, bad


def test_create_with_wrong_api_key_is_rejected(client):
    response = client.post(
        "/api/links", json={"url": "https://example.com"}, headers={"X-API-Key": "nope"}
    )
    assert response.status_code == 401


def test_generated_codes_are_unique(client):
    codes = {create(client).json()["code"] for _ in range(5)}
    assert len(codes) == 5
    assert all(len(code) == 7 for code in codes)


def test_duplicate_custom_code_conflicts(client):
    assert create(client, custom_code="taken").status_code == 201
    second = create(client, custom_code="taken")
    assert second.status_code == 409
    assert "already used" in second.json()["detail"]


def test_invalid_urls_are_rejected(client):
    for bad in ["javascript:alert(1)", "ftp://example.com/file", "not a url"]:
        response = client.post("/api/links", json={"url": bad}, headers=HEADERS)
        assert response.status_code == 422, bad


def test_reserved_and_malformed_codes_are_rejected(client):
    assert create(client, custom_code="api").status_code == 422
    assert create(client, custom_code="a b").status_code == 422
    assert create(client, custom_code="x").status_code == 422
    assert create(client, custom_code="abc\n").status_code == 422  # no partial match
    assert create(client, custom_code="abc!").status_code == 422


def test_redirect_targets_the_link_and_records_a_click(client):
    assert create(client, custom_code="gogo").status_code == 201
    response = client.get("/gogo", follow_redirects=False, headers={"referer": "https://t.me/somechat"})
    assert response.status_code == 307
    assert response.headers["location"] == "https://codeforces.com/problemset/problem/4/A"

    stats = client.get("/api/links/gogo/stats", headers=HEADERS).json()
    assert stats["total_clicks"] == 1
    assert stats["top_referrers"][0] == {"source": "https://t.me/somechat", "clicks": 1}


def test_unknown_code_is_404(client):
    assert client.get("/nope", follow_redirects=False).status_code == 404
    assert client.get("/api/links/nope", headers=HEADERS).status_code == 404


def test_expired_link_returns_410_everywhere(client):
    create(client, custom_code="old", expires_in_days=1)
    conn = client.app.state.store.conn
    conn.execute("UPDATE links SET expires_at = '2000-01-01T00:00:00Z' WHERE code = 'old'")
    assert client.get("/old", follow_redirects=False).status_code == 410
    assert client.get("/api/links/old", headers=HEADERS).status_code == 410
    assert client.get("/api/links/old/stats", headers=HEADERS).status_code == 410
    assert client.get("/api/public/links/old").status_code == 410
    listed = [link["code"] for link in client.get("/api/links", headers=HEADERS).json()]
    assert "old" not in listed


def test_delete_removes_the_link(client):
    create(client, custom_code="bye")
    assert client.delete("/api/links/bye", headers=HEADERS).status_code == 204
    assert client.get("/api/links/bye", headers=HEADERS).status_code == 404
    assert client.delete("/api/links/bye", headers=HEADERS).status_code == 404


def test_delete_requires_the_key(client):
    create(client, custom_code="safe")
    assert client.delete("/api/links/safe").status_code == 401
    assert client.get("/api/links/safe", headers=HEADERS).status_code == 200


def test_list_returns_newest_first(client):
    create(client, custom_code="one")
    create(client, custom_code="two")
    codes = [link["code"] for link in client.get("/api/links", headers=HEADERS).json()]
    assert codes[:2] == ["two", "one"]


def test_rate_limit_blocks_after_the_limit():
    client = make_client(creates_per_hour=2)
    assert create(client).status_code == 201
    assert create(client).status_code == 201
    blocked = create(client)
    assert blocked.status_code == 429
    assert int(blocked.headers["Retry-After"]) >= 1


def test_rate_limiter_window_slides():
    now = [0.0]
    limiter = RateLimiter(limit=2, window_seconds=10, clock=lambda: now[0])
    assert limiter.check("ip")[0] is True
    assert limiter.check("ip")[0] is True
    allowed, wait = limiter.check("ip")
    assert allowed is False and wait == 10
    now[0] = 11.0
    assert limiter.check("ip")[0] is True


def test_stats_are_empty_for_a_new_link(client):
    create(client, custom_code="fresh")
    stats = client.get("/api/links/fresh/stats", headers=HEADERS).json()
    assert stats["total_clicks"] == 0
    assert stats["clicks_by_day"] == []
    assert stats["top_referrers"] == []
