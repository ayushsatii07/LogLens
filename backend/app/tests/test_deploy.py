"""Tests for cross-origin use (Task 10): CORS headers and cookie flags."""

import pytest
from fastapi.testclient import TestClient

from app.main import app

KEY = "test-key-123"
USER = "admin"
PASSWORD = "test-pass"
FRONTEND = "https://loglens-web.onrender.com"


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("LOGLENS_API_KEY", KEY)
    monkeypatch.setenv("LOGLENS_DB", str(tmp_path / "test.db"))
    monkeypatch.setenv("LOGLENS_USER", USER)
    monkeypatch.setenv("LOGLENS_PASSWORD", PASSWORD)
    monkeypatch.setenv("LOGLENS_CORS_ORIGINS", FRONTEND)
    monkeypatch.delenv("LOGLENS_COOKIE_SAMESITE", raising=False)
    monkeypatch.delenv("LOGLENS_COOKIE_SECURE", raising=False)
    with TestClient(app) as c:
        yield c


def test_allowed_origin_gets_cors_headers(client):
    r = client.get("/health", headers={"Origin": FRONTEND})
    assert r.status_code == 200
    assert r.headers["access-control-allow-origin"] == FRONTEND
    assert r.headers["access-control-allow-credentials"] == "true"


def test_other_origin_gets_no_cors_headers(client):
    r = client.get("/health", headers={"Origin": "https://evil.example"})
    assert "access-control-allow-origin" not in r.headers


def test_request_without_origin_gets_no_cors_headers(client):
    r = client.get("/health")
    assert "access-control-allow-origin" not in r.headers


def test_preflight_is_answered_without_login(client):
    r = client.options(
        "/alerts",
        headers={
            "Origin": FRONTEND,
            "Access-Control-Request-Method": "GET",
            "Access-Control-Request-Headers": "content-type",
        },
    )
    assert r.status_code == 204
    assert r.headers["access-control-allow-origin"] == FRONTEND
    assert r.headers["access-control-allow-credentials"] == "true"
    assert "content-type" in r.headers["access-control-allow-headers"].lower()


def test_cors_is_off_when_the_setting_is_empty(client, monkeypatch):
    monkeypatch.delenv("LOGLENS_CORS_ORIGINS")
    r = client.get("/health", headers={"Origin": FRONTEND})
    assert "access-control-allow-origin" not in r.headers


def test_login_and_alerts_from_the_frontend_origin(client):
    r = client.post(
        "/auth/login",
        headers={"Origin": FRONTEND},
        json={"username": USER, "password": PASSWORD},
    )
    assert r.status_code == 200
    assert r.headers["access-control-allow-origin"] == FRONTEND
    r = client.get("/alerts", headers={"Origin": FRONTEND})
    assert r.status_code == 200
    assert r.headers["access-control-allow-origin"] == FRONTEND


def test_samesite_none_sets_a_secure_cookie(client, monkeypatch):
    monkeypatch.setenv("LOGLENS_COOKIE_SAMESITE", "none")
    r = client.post("/auth/login", json={"username": USER, "password": PASSWORD})
    set_cookie = r.headers["set-cookie"].lower()
    assert "samesite=none" in set_cookie
    assert "secure" in set_cookie


def test_default_cookie_is_lax_and_not_secure(client):
    r = client.post("/auth/login", json={"username": USER, "password": PASSWORD})
    set_cookie = r.headers["set-cookie"].lower()
    assert "samesite=lax" in set_cookie
    assert "; secure" not in set_cookie
