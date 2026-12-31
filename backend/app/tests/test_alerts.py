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
    monkeypatch.setenv("LOGLENS_USER", "admin")
    monkeypatch.setenv("LOGLENS_PASSWORD", "test-pass")
    with TestClient(app) as c:
        r = c.post("/auth/login", json={"username": "admin", "password": "test-pass"})
        assert r.status_code == 200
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


def test_alerts_filter_by_severity(client):
    post_burst(client, ip="203.0.113.7", start=0)  # brute_force -> high
    errors = [
        {
            "ts": (START + timedelta(seconds=100 + i * 4)).isoformat(),
            "source": "web-1",
            "ip": "198.51.100.5",
            "method": "GET",
            "path": "/api/orders",
            "status": 500,
            "message": "GET /api/orders returned 500",
            "raw": "line",
        }
        for i in range(10)
    ]
    r = client.post("/events", json=errors, headers={"X-API-Key": KEY})
    assert r.status_code == 200

    assert client.get("/alerts").json()["count"] == 2
    high = client.get("/alerts?severity=high").json()
    assert [a["rule"] for a in high["alerts"]] == ["brute_force"]
    medium = client.get("/alerts?severity=medium").json()
    assert [a["rule"] for a in medium["alerts"]] == ["server_errors"]
    assert client.get("/alerts?severity=low").json() == {"count": 0, "alerts": []}
    assert client.get("/alerts?severity=extreme").status_code == 422

    # Acked alerts stay hidden when a severity filter is used.
    alert_id = high["alerts"][0]["id"]
    client.post(f"/alerts/{alert_id}/ack")
    assert client.get("/alerts?severity=high").json() == {"count": 0, "alerts": []}
    assert client.get("/alerts?severity=medium").json()["count"] == 1


def test_ack_marks_alert_and_hides_it_from_the_list(client):
    post_burst(client, count=7)
    alert = client.get("/alerts").json()["alerts"][0]
    assert alert["status"] == "open"

    r = client.post(f"/alerts/{alert['id']}/ack")
    assert r.status_code == 200
    body = r.json()
    assert body["id"] == alert["id"]
    assert body["status"] == "ack"
    assert body["count"] == 7
    assert body["summary"] == alert["summary"]

    assert client.get("/alerts").json() == {"count": 0, "alerts": []}

    conn = connect()
    row = conn.execute("SELECT status FROM alerts WHERE id = ?", (alert["id"],)).fetchone()
    conn.close()
    assert row["status"] == "ack"

    # The events are not touched.
    assert client.get("/events").json()["count"] == 7


def test_ack_twice_is_ok(client):
    post_burst(client, count=5)
    alert_id = client.get("/alerts").json()["alerts"][0]["id"]
    assert client.post(f"/alerts/{alert_id}/ack").status_code == 200
    r = client.post(f"/alerts/{alert_id}/ack")
    assert r.status_code == 200
    assert r.json()["status"] == "ack"
    assert client.get("/alerts").json()["count"] == 0


def test_ack_missing_alert_is_404(client):
    r = client.post("/alerts/999/ack")
    assert r.status_code == 404
    assert r.json() == {"detail": "Alert not found"}


def test_ack_keeps_other_alerts_open(client):
    post_burst(client, ip="198.51.100.9", start=0)
    post_burst(client, ip="203.0.113.7", start=300)
    alerts = client.get("/alerts").json()["alerts"]
    assert len(alerts) == 2

    client.post(f"/alerts/{alerts[0]['id']}/ack")
    left = client.get("/alerts").json()
    assert left["count"] == 1
    assert left["alerts"][0]["ip"] == "198.51.100.9"


def test_new_burst_after_ack_opens_a_new_alert(client):
    post_burst(client, count=7)
    first_id = client.get("/alerts").json()["alerts"][0]["id"]
    client.post(f"/alerts/{first_id}/ack")

    post_burst(client, start=300, count=5)
    body = client.get("/alerts").json()
    assert body["count"] == 1
    assert body["alerts"][0]["id"] != first_id
    assert body["alerts"][0]["count"] == 5
    assert body["alerts"][0]["status"] == "open"


def test_alerts_limit_and_validation(client):
    post_burst(client, ip="198.51.100.9", start=0)
    post_burst(client, ip="203.0.113.7", start=300)
    body = client.get("/alerts?limit=1").json()
    assert body["count"] == 1 and body["alerts"][0]["ip"] == "203.0.113.7"
    assert client.get("/alerts?limit=0").status_code == 422
    assert client.get("/alerts?limit=1000").status_code == 422
