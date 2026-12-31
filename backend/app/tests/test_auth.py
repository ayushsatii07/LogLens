import time

import pytest
from fastapi.testclient import TestClient

from app.auth import SESSION_COOKIE, SESSION_TTL_SECONDS, make_session, read_session
from app.main import app

KEY = "test-key-123"
USER = "admin"
PASSWORD = "test-pass"


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("LOGLENS_API_KEY", KEY)
    monkeypatch.setenv("LOGLENS_DB", str(tmp_path / "test.db"))
    monkeypatch.setenv("LOGLENS_USER", USER)
    monkeypatch.setenv("LOGLENS_PASSWORD", PASSWORD)
    monkeypatch.delenv("LOGLENS_SESSION_SECRET", raising=False)
    with TestClient(app) as c:
        yield c


def login(client, username=USER, password=PASSWORD):
    return client.post("/auth/login", json={"username": username, "password": password})


def test_dashboard_endpoints_need_login(client):
    assert client.get("/auth/me").status_code == 401
    assert client.get("/events").status_code == 401
    assert client.get("/alerts").status_code == 401
    assert client.get("/stats/events-per-minute").status_code == 401
    assert client.post("/alerts/1/ack").status_code == 401
    assert client.get("/health").status_code == 200


def test_agent_ingest_still_uses_api_key_without_login(client):
    event = {
        "ts": "2026-12-29T10:15:02Z",
        "source": "auth-1",
        "ip": "203.0.113.7",
        "method": "POST",
        "path": "/login",
        "status": 401,
        "message": "Failed login for admin",
        "raw": "line",
    }
    assert client.post("/events", json=event).status_code == 401
    r = client.post("/events", json=event, headers={"X-API-Key": KEY})
    assert r.status_code == 200
    assert r.json() == {"saved": 1}


def test_login_with_wrong_password_is_401(client):
    r = login(client, password="wrong")
    assert r.status_code == 401
    assert r.json() == {"detail": "Wrong username or password"}
    assert SESSION_COOKIE not in r.cookies
    assert client.get("/auth/me").status_code == 401


def test_login_with_wrong_user_is_401(client):
    r = login(client, username="root")
    assert r.status_code == 401
    assert client.get("/auth/me").status_code == 401


def test_login_sets_cookie_and_opens_the_dashboard(client):
    r = login(client)
    assert r.status_code == 200
    assert r.json() == {"ok": True, "user": USER}

    set_cookie = r.headers["set-cookie"].lower()
    assert f"{SESSION_COOKIE}=" in set_cookie
    assert "httponly" in set_cookie
    assert "samesite=lax" in set_cookie
    assert "path=/" in set_cookie

    assert client.get("/auth/me").json() == {"user": USER}
    assert client.get("/events").json() == {"count": 0, "events": []}
    assert client.get("/alerts").json() == {"count": 0, "alerts": []}
    assert client.get("/stats/events-per-minute").status_code == 200


def test_logout_clears_the_cookie(client):
    login(client)
    r = client.post("/auth/logout")
    assert r.status_code == 200
    assert r.json() == {"ok": True}
    assert client.get("/auth/me").status_code == 401
    assert client.get("/alerts").status_code == 401


def test_bad_cookie_is_401(client):
    client.cookies.set(SESSION_COOKIE, "admin:9999999999:not-a-signature")
    assert client.get("/auth/me").status_code == 401
    client.cookies.set(SESSION_COOKIE, "garbage")
    assert client.get("/auth/me").status_code == 401


def test_expired_session_is_refused(client):
    old = make_session(USER, now=int(time.time()) - SESSION_TTL_SECONDS - 10)
    assert read_session(old) is None
    client.cookies.set(SESSION_COOKIE, old)
    assert client.get("/auth/me").status_code == 401


def test_session_for_another_user_is_refused(client):
    token = make_session("other")
    assert read_session(token) is None
    client.cookies.set(SESSION_COOKIE, token)
    assert client.get("/auth/me").status_code == 401


def test_login_is_not_set_up(client, monkeypatch):
    monkeypatch.delenv("LOGLENS_PASSWORD")
    r = login(client)
    assert r.status_code == 503
    assert "not set up" in r.json()["detail"]

    monkeypatch.setenv("LOGLENS_PASSWORD", "change-me")
    r = login(client, password="change-me")
    assert r.status_code == 503
    assert client.get("/auth/me").status_code == 401


def test_good_session_token_round_trip(client):
    token = make_session(USER)
    assert read_session(token) == USER
    client.cookies.set(SESSION_COOKIE, token)
    assert client.get("/auth/me").json() == {"user": USER}
