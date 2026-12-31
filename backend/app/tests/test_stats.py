from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app.main import app

KEY = "test-key-123"
START = datetime(2026, 12, 29, 10, 15, 2, tzinfo=timezone.utc)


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


def post(client, seconds_after_start, ip="203.0.113.5"):
    events = [
        {
            "ts": (START + timedelta(seconds=s)).isoformat(),
            "source": "web-1",
            "ip": ip,
            "method": "GET",
            "path": "/pricing",
            "status": 200,
            "message": "ok",
            "raw": "line",
        }
        for s in seconds_after_start
    ]
    r = client.post("/events", json=events, headers={"X-API-Key": KEY})
    assert r.status_code == 200


def test_events_per_minute_empty(client):
    r = client.get("/stats/events-per-minute")
    assert r.status_code == 200
    assert r.json() == {"count": 0, "events": 0, "buckets": []}


def test_events_per_minute_counts_buckets_oldest_first(client):
    # 10:15:02, 10:15:30, 10:15:59 -> minute 10:15 (3 events)
    # 10:16:00 -> minute 10:16 (1 event)
    # 10:17:10, 10:17:20 -> minute 10:17 (2 events)
    post(client, [0, 28, 57, 58, 128, 138])
    r = client.get("/stats/events-per-minute")
    assert r.status_code == 200
    assert r.json() == {
        "count": 3,
        "events": 6,
        "buckets": [
            {"minute": "2026-12-29T10:15", "count": 3},
            {"minute": "2026-12-29T10:16", "count": 1},
            {"minute": "2026-12-29T10:17", "count": 2},
        ],
    }


def test_events_per_minute_keeps_newest_minutes(client):
    # One event in each of 5 different minutes.
    post(client, [0, 60, 120, 180, 240])
    body = client.get("/stats/events-per-minute?minutes=2").json()
    assert body["count"] == 2
    assert body["events"] == 2
    assert [b["minute"] for b in body["buckets"]] == [
        "2026-12-29T10:18",
        "2026-12-29T10:19",
    ]


def test_events_per_minute_validation(client):
    assert client.get("/stats/events-per-minute?minutes=0").status_code == 422
    assert client.get("/stats/events-per-minute?minutes=121").status_code == 422
    assert client.get("/stats/events-per-minute?minutes=1").status_code == 200
