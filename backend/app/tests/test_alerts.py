from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app.db import connect
from app.main import app

KEY = "test-key-123"
START = datetime(2026, 12, 29, 10, 15, 2, tzinfo=timezone.utc)


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("LOGLENS_API_KEY", KEY)
    monkeypatch.setenv("LOGLENS_DB", str(tmp_path / "test.db"))
    with TestClient(app) as c:
        yield c


def post_burst(client, ip="203.0.113.7", start=0, count=5):
    events = [
        {
            "ts": (START + timedelta(seconds=start + i * 5)).isoformat(),
            "source": "auth-1",
            "ip": ip,
            "method": "POST",
            "path": "/login",
            "status": 401,
            "message": "Failed login for admin",
            "raw": "line",
        }
        for i in range(count)
    ]
    r = client.post("/events", json=events, headers={"X-API-Key": KEY})
    assert r.status_code == 200


def test_alerts_empty(client):
    r = client.get("/alerts")
    assert r.status_code == 200
    assert r.json() == {"count": 0, "alerts": []}


def test_alerts_returns_open_alert_with_fields(client):
    post_burst(client, count=7)
    r = client.get("/alerts")
    body = r.json()
    assert body["count"] == 1
    a = body["alerts"][0]
    assert a["rule"] == "brute_force"
    assert a["severity"] == "high"
    assert a["ip"] == "203.0.113.7"
    assert a["first_seen"] == "2026-12-29T10:15:02Z"
    assert a["last_seen"] == "2026-12-29T10:15:32Z"
    assert a["count"] == 7
    assert a["summary"] == "7 failed logins from 203.0.113.7 in 30 s"
    assert a["status"] == "open"
    assert a["created_at"]


def test_alerts_newest_first_and_hides_acked(client):
    post_burst(client, ip="198.51.100.9", start=0)
    post_burst(client, ip="203.0.113.7", start=300)

    conn = connect()
    with conn:
        conn.execute("UPDATE alerts SET status = 'ack' WHERE ip = '198.51.100.9'")
    conn.close()

    body = client.get("/alerts").json()
    assert [a["ip"] for a in body["alerts"]] == ["203.0.113.7"]


def test_alerts_newest_first_with_activity(client):
    post_burst(client, ip="198.51.100.9", start=0)
    post_burst(client, ip="203.0.113.7", start=300)
    body = client.get("/alerts").json()
    assert [a["ip"] for a in body["alerts"]] == ["203.0.113.7", "198.51.100.9"]

    # New lines for the older alert move it to the top.
    post_burst(client, ip="198.51.100.9", start=600)
    body = client.get("/alerts").json()
    assert [a["ip"] for a in body["alerts"]] == ["198.51.100.9", "203.0.113.7"]


def test_alerts_limit_and_validation(client):
    post_burst(client, ip="198.51.100.9", start=0)
    post_burst(client, ip="203.0.113.7", start=300)
    body = client.get("/alerts?limit=1").json()
    assert body["count"] == 1 and body["alerts"][0]["ip"] == "203.0.113.7"
    assert client.get("/alerts?limit=0").status_code == 422
    assert client.get("/alerts?limit=1000").status_code == 422
