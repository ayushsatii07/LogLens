from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app.db import connect
from app.detectors import brute_force
from app.main import app
from app.models import EventIn

KEY = "test-key-123"
START = datetime(2026, 12, 29, 10, 15, 2, tzinfo=timezone.utc)


def failed_login(seconds: int, ip: str = "203.0.113.7") -> EventIn:
    """A 401 on /login, `seconds` after START."""
    return EventIn(
        ts=START + timedelta(seconds=seconds),
        source="auth-1",
        ip=ip,
        method="POST",
        path="/login",
        status=401,
        message="Failed login for admin",
        raw="line",
    )


def test_fires_on_7_failed_logins_in_40_s():
    events = [failed_login(s) for s in (0, 7, 14, 20, 27, 33, 40)]
    alerts = brute_force.detect(events)
    assert alerts == [
        {
            "rule": "brute_force",
            "severity": "high",
            "ip": "203.0.113.7",
            "first_seen": "2026-12-29T10:15:02Z",
            "last_seen": "2026-12-29T10:15:42Z",
            "count": 7,
            "summary": "7 failed logins from 203.0.113.7 in 40 s",
        }
    ]


def test_does_not_fire_on_4_failed_logins_in_40_s():
    events = [failed_login(s) for s in (0, 13, 26, 40)]
    assert brute_force.detect(events) == []


def test_does_not_fire_on_5_over_10_minutes():
    events = [failed_login(s) for s in (0, 150, 300, 450, 600)]
    assert brute_force.detect(events) == []


def test_fires_on_5_in_exactly_60_s():
    events = [failed_login(s) for s in (0, 15, 30, 45, 60)]
    alerts = brute_force.detect(events)
    assert len(alerts) == 1
    assert alerts[0]["count"] == 5
    assert alerts[0]["summary"] == "5 failed logins from 203.0.113.7 in 60 s"


def test_ignores_other_paths_and_statuses():
    base = [failed_login(s) for s in (0, 5, 10, 15)]
    other_path = [
        failed_login(s).model_copy(update={"path": "/admin"}) for s in (16, 17, 18, 19)
    ]
    ok_status = [
        failed_login(s).model_copy(update={"status": 200}) for s in (16, 17, 18, 19)
    ]
    assert brute_force.detect(base + other_path) == []
    assert brute_force.detect(base + ok_status) == []


def test_two_ips_are_separate_and_order_does_not_matter():
    events = [failed_login(s, ip="198.51.100.9") for s in (0, 10, 20, 30, 40)]
    events += [failed_login(s, ip="203.0.113.7") for s in (40, 0, 20, 10, 30)]
    alerts = brute_force.detect(events)
    assert [a["ip"] for a in alerts] == ["198.51.100.9", "203.0.113.7"]
    assert all(a["count"] == 5 for a in alerts)


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("LOGLENS_API_KEY", KEY)
    monkeypatch.setenv("LOGLENS_DB", str(tmp_path / "test.db"))
    with TestClient(app) as c:
        yield c


def post(client, events):
    payload = [e.model_dump(mode="json") for e in events]
    r = client.post("/events", json=payload, headers={"X-API-Key": KEY})
    assert r.status_code == 200
    return r.json()


def alerts_in_db():
    conn = connect()
    try:
        return [dict(r) for r in conn.execute("SELECT * FROM alerts ORDER BY id").fetchall()]
    finally:
        conn.close()


def test_post_burst_saves_one_alert(client):
    events = [failed_login(s) for s in (0, 7, 14, 20, 27, 33, 40)]
    assert post(client, events) == {"saved": 7}
    alerts = alerts_in_db()
    assert len(alerts) == 1
    a = alerts[0]
    assert a["rule"] == "brute_force"
    assert a["severity"] == "high"
    assert a["ip"] == "203.0.113.7"
    assert a["status"] == "open"
    assert a["count"] == 7
    assert a["first_seen"] == "2026-12-29T10:15:02Z"
    assert a["last_seen"] == "2026-12-29T10:15:42Z"
    assert a["summary"] == "7 failed logins from 203.0.113.7 in 40 s"


def test_second_burst_adds_to_open_alert(client):
    post(client, [failed_login(s) for s in (0, 7, 14, 20, 27, 33, 40)])
    post(client, [failed_login(s) for s in (300, 305, 310, 315, 320)])
    alerts = alerts_in_db()
    assert len(alerts) == 1
    a = alerts[0]
    assert a["count"] == 12
    assert a["first_seen"] == "2026-12-29T10:15:02Z"
    assert a["last_seen"] == "2026-12-29T10:20:22Z"
    assert a["summary"] == "12 failed logins from 203.0.113.7 in 320 s"


def test_small_batch_saves_no_alert(client):
    post(client, [failed_login(s) for s in (0, 13, 26, 40)])
    assert alerts_in_db() == []


def test_other_ip_gets_its_own_alert(client):
    post(client, [failed_login(s) for s in (0, 7, 14, 20, 27, 33, 40)])
    post(client, [failed_login(s, ip="198.51.100.9") for s in (0, 8, 16, 24, 32)])
    alerts = alerts_in_db()
    assert [(a["ip"], a["count"]) for a in alerts] == [
        ("203.0.113.7", 7),
        ("198.51.100.9", 5),
    ]


def test_acked_alert_is_not_reused(client):
    post(client, [failed_login(s) for s in (0, 7, 14, 20, 27, 33, 40)])
    conn = connect()
    with conn:
        conn.execute("UPDATE alerts SET status = 'ack'")
    conn.close()

    post(client, [failed_login(s) for s in (300, 305, 310, 315, 320)])
    alerts = alerts_in_db()
    assert [(a["status"], a["count"]) for a in alerts] == [("ack", 7), ("open", 5)]
