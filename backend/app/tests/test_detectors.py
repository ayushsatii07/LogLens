import importlib.util
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.db import connect
from app.detectors import brute_force, scanner, server_errors
from app.main import app
from app.models import EventIn

KEY = "test-key-123"
START = datetime(2026, 12, 29, 10, 15, 2, tzinfo=timezone.utc)
ROOT = Path(__file__).resolve().parents[3]
AGENT_PATH = ROOT / "agent" / "agent.py"
SAMPLE_LOGS = ROOT / "sample-logs"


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
    monkeypatch.setenv("LOGLENS_USER", "admin")
    monkeypatch.setenv("LOGLENS_PASSWORD", "test-pass")
    with TestClient(app) as c:
        r = c.post("/auth/login", json={"username": "admin", "password": "test-pass"})
        assert r.status_code == 200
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


def web_event(seconds: int, status: int, ip: str = "203.0.113.5", path: str = "/api/orders") -> EventIn:
    """A web request, `seconds` after START."""
    return EventIn(
        ts=START + timedelta(seconds=seconds),
        source="web-1",
        ip=ip,
        method="GET",
        path=path,
        status=status,
        message=f"GET {path} returned {status}",
        raw="line",
    )


def test_server_errors_fires_on_12_in_44_s():
    events = [web_event(s * 4, 500, ip=f"198.51.100.{s}") for s in range(12)]
    alerts = server_errors.detect(events)
    assert alerts == [
        {
            "rule": "server_errors",
            "severity": "medium",
            "ip": None,
            "first_seen": "2026-12-29T10:15:02Z",
            "last_seen": "2026-12-29T10:15:46Z",
            "count": 12,
            "summary": "12 server errors in 44 s",
        }
    ]


def test_server_errors_counts_all_5xx_statuses():
    events = [web_event(s, status) for s, status in enumerate([500, 502, 503, 504] * 3)]
    alerts = server_errors.detect(events)
    assert len(alerts) == 1
    assert alerts[0]["count"] == 12


def test_server_errors_does_not_fire_on_9_in_44_s():
    events = [web_event(s * 5, 500) for s in range(9)]
    assert server_errors.detect(events) == []


def test_server_errors_does_not_fire_on_10_over_10_minutes():
    events = [web_event(s * 66, 500) for s in range(10)]
    assert server_errors.detect(events) == []


def test_server_errors_ignores_other_statuses():
    events = [web_event(s * 4, 500) for s in range(9)]
    events += [web_event(s * 4, status) for s in range(3) for status in (200, 404, 401)]
    assert server_errors.detect(events) == []


def test_scanner_fires_on_22_404s_in_42_s():
    events = [web_event(s * 2, 404, ip="203.0.113.99", path=f"/wp-{s}") for s in range(22)]
    alerts = scanner.detect(events)
    assert alerts == [
        {
            "rule": "scanner",
            "severity": "low",
            "ip": "203.0.113.99",
            "first_seen": "2026-12-29T10:15:02Z",
            "last_seen": "2026-12-29T10:15:44Z",
            "count": 22,
            "summary": "22 404 responses from 203.0.113.99 in 42 s",
        }
    ]


def test_scanner_does_not_fire_on_19_in_40_s():
    events = [web_event(s * 2, 404, ip="203.0.113.99") for s in range(19)]
    assert scanner.detect(events) == []


def test_scanner_does_not_fire_on_20_over_10_minutes():
    events = [web_event(s * 30, 404, ip="203.0.113.99") for s in range(20)]
    assert scanner.detect(events) == []


def test_scanner_ignores_other_statuses_and_splits_ips():
    base = [web_event(s * 2, 404, ip="203.0.113.99") for s in range(10)]
    other_ip = [web_event(s * 2, 404, ip="198.51.100.9") for s in range(10)]
    assert scanner.detect(base + other_ip) == []

    other_status = [web_event(s * 2, 401, ip="203.0.113.99") for s in range(10)]
    assert scanner.detect(base + other_status) == []


def test_scanner_fires_on_20_in_exactly_60_s():
    times = [s * 3 for s in range(19)] + [60]
    events = [web_event(s, 404, ip="203.0.113.99") for s in times]
    alerts = scanner.detect(events)
    assert len(alerts) == 1
    assert alerts[0]["count"] == 20
    assert alerts[0]["summary"] == "20 404 responses from 203.0.113.99 in 60 s"


def test_post_server_errors_saves_and_merges_alert_without_ip(client):
    post(client, [web_event(s * 4, 500) for s in range(12)])
    alerts = alerts_in_db()
    assert len(alerts) == 1
    a = alerts[0]
    assert a["rule"] == "server_errors"
    assert a["severity"] == "medium"
    assert a["ip"] is None
    assert a["count"] == 12
    assert a["summary"] == "12 server errors in 44 s"

    post(client, [web_event(300 + s * 4, 500) for s in range(10)])
    alerts = alerts_in_db()
    assert len(alerts) == 1
    assert alerts[0]["count"] == 22
    assert alerts[0]["last_seen"] == "2026-12-29T10:20:38Z"
    assert alerts[0]["summary"] == "22 server errors in 336 s"


def test_post_scanner_burst_saves_alert(client):
    post(client, [web_event(s * 2, 404, ip="203.0.113.99") for s in range(22)])
    alerts = alerts_in_db()
    assert len(alerts) == 1
    a = alerts[0]
    assert a["rule"] == "scanner"
    assert a["severity"] == "low"
    assert a["ip"] == "203.0.113.99"
    assert a["count"] == 22
    assert a["summary"] == "22 404 responses from 203.0.113.99 in 42 s"


def test_sample_logs_create_three_alerts(client, tmp_path):
    spec = importlib.util.spec_from_file_location("loglens_agent", AGENT_PATH)
    agent = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(agent)
    files = {name: SAMPLE_LOGS / name for name in ("auth.log", "web.log")}
    result = agent.run_once(
        client,
        api_url="http://testserver",
        api_key=KEY,
        files=files,
        state_path=tmp_path / "state.json",
    )
    assert result["sent"] == 200
    got = {a["rule"]: a for a in alerts_in_db()}
    assert sorted(got) == ["brute_force", "scanner", "server_errors"]
    assert (got["brute_force"]["severity"], got["brute_force"]["ip"], got["brute_force"]["count"]) == (
        "high",
        "203.0.113.7",
        7,
    )
    assert got["brute_force"]["summary"] == "7 failed logins from 203.0.113.7 in 40 s"
    assert (got["server_errors"]["severity"], got["server_errors"]["ip"], got["server_errors"]["count"]) == (
        "medium",
        None,
        12,
    )
    assert (got["scanner"]["severity"], got["scanner"]["ip"], got["scanner"]["count"]) == (
        "low",
        "203.0.113.99",
        22,
    )
    assert got["scanner"]["summary"] == "22 404 responses from 203.0.113.99 in 42 s"
