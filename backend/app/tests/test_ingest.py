import threading

import pytest
from fastapi.testclient import TestClient

from app.db import connect, init_db
from app.main import app

KEY = "test-key-123"


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("LOGLENS_API_KEY", KEY)
    monkeypatch.setenv("LOGLENS_DB", str(tmp_path / "test.db"))
    monkeypatch.setenv("LOGLENS_USER", "admin")
    monkeypatch.setenv("LOGLENS_PASSWORD", "test-pass")
    with TestClient(app) as c:
        r = c.post("/auth/login", json={"username": "admin", "password": "test-pass"})
        assert r.status_code == 200
        yield c


def event(ts="2026-12-29T10:15:02Z", **extra):
    data = {
        "ts": ts,
        "source": "web-1",
        "ip": "203.0.113.7",
        "method": "POST",
        "path": "/login",
        "status": 401,
        "message": "Failed login for admin",
        "raw": "2026-12-29 10:15:02 POST /login 401 Failed login for admin",
    }
    data.update(extra)
    return data


def test_post_without_key_is_401(client):
    r = client.post("/events", json=event())
    assert r.status_code == 401


def test_post_with_wrong_key_is_401(client):
    r = client.post("/events", json=event(), headers={"X-API-Key": "nope"})
    assert r.status_code == 401
    r = client.get("/events")
    assert r.json() == {"count": 0, "events": []}


def test_post_one_event_and_read_it_back(client):
    r = client.post("/events", json=event(), headers={"X-API-Key": KEY})
    assert r.status_code == 200
    assert r.json() == {"saved": 1}

    r = client.get("/events")
    body = r.json()
    assert body["count"] == 1
    row = body["events"][0]
    assert row["ip"] == "203.0.113.7"
    assert row["status"] == 401
    assert row["path"] == "/login"
    assert row["ts"] == "2026-12-29T10:15:02Z"
    assert row["received_at"]


def test_post_list_and_newest_first_with_limit(client):
    batch = [
        event(ts="2026-12-29T10:15:00Z", message="first"),
        event(ts="2026-12-29T10:15:05Z", message="second"),
        event(ts="2026-12-29T10:15:09Z", message="third"),
    ]
    r = client.post("/events", json=batch, headers={"X-API-Key": KEY})
    assert r.json() == {"saved": 3}

    r = client.get("/events?limit=2")
    body = r.json()
    assert body["count"] == 2
    assert [e["message"] for e in body["events"]] == ["third", "second"]


def test_ts_is_stored_in_utc(client):
    r = client.post(
        "/events",
        json=event(ts="2026-12-29T15:45:02+05:30"),
        headers={"X-API-Key": KEY},
    )
    assert r.status_code == 200
    row = client.get("/events").json()["events"][0]
    assert row["ts"] == "2026-12-29T10:15:02Z"


def test_search_events_by_ip(client):
    batch = [
        event(ts="2026-12-29T10:15:00Z", ip="203.0.113.7", message="a"),
        event(ts="2026-12-29T10:15:05Z", ip="203.0.113.99", message="b"),
        event(ts="2026-12-29T10:15:09Z", ip="198.51.100.9", message="c"),
        event(ts="2026-12-29T10:15:12Z", ip=None, message="d"),
    ]
    r = client.post("/events", json=batch, headers={"X-API-Key": KEY})
    assert r.json() == {"saved": 4}

    # Part of an IP matches all events with that part.
    body = client.get("/events?ip=203.0.113").json()
    assert [e["message"] for e in body["events"]] == ["b", "a"]

    # A full IP matches only that IP.
    body = client.get("/events?ip=198.51.100.9").json()
    assert [e["message"] for e in body["events"]] == ["c"]

    # Unknown IP gives an empty list, and limit still works with a search.
    assert client.get("/events?ip=192.0.2.1").json() == {"count": 0, "events": []}
    body = client.get("/events?ip=203.0.113&limit=1").json()
    assert body["count"] == 1 and body["events"][0]["message"] == "b"

    # A blank search is the same as no search.
    assert client.get("/events?ip=").json()["count"] == 4

    # Wildcard characters are plain text, not patterns.
    assert client.get("/events?ip=%").json() == {"count": 0, "events": []}


def test_bad_event_is_422(client):
    bad = event(status=999)
    r = client.post("/events", json=bad, headers={"X-API-Key": KEY})
    assert r.status_code == 422
    r = client.post("/events", json={"ip": "1.2.3.4"}, headers={"X-API-Key": KEY})
    assert r.status_code == 422


def test_limit_out_of_range_is_422(client):
    assert client.get("/events?limit=0").status_code == 422
    assert client.get("/events?limit=1000").status_code == 422


def test_db_connection_can_cross_threads(tmp_path, monkeypatch):
    """FastAPI runs the DB dependency and the route in different worker threads."""
    monkeypatch.setenv("LOGLENS_DB", str(tmp_path / "test.db"))
    init_db()
    conn = connect()
    try:
        result = {}

        def work():
            result["one"] = conn.execute("SELECT 1").fetchone()[0]

        t = threading.Thread(target=work)
        t.start()
        t.join()
        assert result["one"] == 1
    finally:
        conn.close()
