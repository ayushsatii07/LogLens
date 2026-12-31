"""Tests for the demo replay script (agent/replay.py)."""

import importlib.util
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from app.main import app

ROOT = Path(__file__).resolve().parents[3]
REPLAY_PATH = ROOT / "agent" / "replay.py"
SAMPLE_LOGS = ROOT / "sample-logs"
KEY = "replay-test-key"
NOW = datetime(2026, 12, 31, 12, 0, 0, tzinfo=timezone.utc)


def load_replay():
    spec = importlib.util.spec_from_file_location("loglens_replay", REPLAY_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


replay = load_replay()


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


def test_load_events_reads_both_sample_logs():
    events = replay.load_events(SAMPLE_LOGS)
    assert len(events) == 200
    times = [replay.parse_ts(ev["ts"]) for ev in events]
    assert times == sorted(times)
    assert {ev["source"] for ev in events} == {"auth-1", "web-1"}


def test_fit_events_puts_the_log_in_the_newest_minutes_and_keeps_order():
    events = replay.load_events(SAMPLE_LOGS)
    fitted = replay.fit_events(events, now=NOW, span_seconds=20 * 60)
    times = [replay.parse_ts(ev["ts"]) for ev in fitted]
    assert times == sorted(times)
    assert times[-1] == NOW
    assert NOW - timedelta(seconds=20 * 60) <= times[0] <= NOW - timedelta(seconds=19 * 60)
    # Raw lines stay the same and no event is lost.
    assert [ev["raw"] for ev in fitted] == [ev["raw"] for ev in events]


def test_plan_batches_spreads_the_replay_over_the_seconds():
    events = replay.fit_events(replay.load_events(SAMPLE_LOGS), now=NOW, span_seconds=20 * 60)
    batches = replay.plan_batches(events, seconds=10)
    slots = [slot for slot, _ in batches]
    assert slots[0] == 0
    assert slots[-1] == 10
    assert slots == sorted(set(slots))
    assert sum(len(batch) for _, batch in batches) == len(events)


def test_plan_batches_keeps_each_burst_in_one_batch():
    events = replay.fit_events(replay.load_events(SAMPLE_LOGS), now=NOW, span_seconds=20 * 60)
    batches = [batch for _, batch in replay.plan_batches(events, seconds=10)]
    in_one = lambda pred: any(sum(1 for ev in batch if pred(ev)) == 7 for batch in batches)
    assert in_one(lambda ev: ev["ip"] == "203.0.113.7" and ev["path"] == "/login" and ev["status"] == 401)
    assert any(sum(1 for ev in batch if (ev["status"] or 0) >= 500) >= 10 for batch in batches)
    assert any(
        sum(1 for ev in batch if ev["ip"] == "203.0.113.99" and ev["status"] == 404) >= 20
        for batch in batches
    )


def test_replay_sends_all_events_and_opens_three_alerts(client):
    events = replay.fit_events(
        replay.load_events(SAMPLE_LOGS),
        now=datetime.now(timezone.utc),
        span_seconds=20 * 60,
    )
    slept: list[float] = []
    clock_now = [0.0]

    def fake_sleep(wait: float) -> None:
        slept.append(wait)
        clock_now[0] += wait

    result = replay.replay(
        client,
        api_url="http://testserver",
        api_key=KEY,
        events=events,
        seconds=10,
        sleep=fake_sleep,
        clock=lambda: clock_now[0],
    )

    assert result["sent"] == 200
    assert sum(slept) <= 10.5
    assert client.get("/events?limit=500").json()["count"] == 200

    alerts = client.get("/alerts").json()["alerts"]
    by_rule = {a["rule"]: a for a in alerts}
    assert sorted(by_rule) == ["brute_force", "scanner", "server_errors"]
    assert by_rule["brute_force"]["count"] == 7
    assert by_rule["server_errors"]["count"] == 12
    assert by_rule["scanner"]["count"] == 22
    assert client.get("/stats/events-per-minute?minutes=30").json()["events"] == 200


def test_replay_with_a_wrong_key_sends_nothing(client):
    events = replay.fit_events(
        replay.load_events(SAMPLE_LOGS)[:5],
        now=datetime.now(timezone.utc),
        span_seconds=10 * 60,
    )
    with pytest.raises(httpx.HTTPStatusError):
        replay.replay(
            client,
            api_url="http://testserver",
            api_key="wrong-key",
            events=events,
            seconds=1,
            sleep=lambda _s: None,
        )
    assert client.get("/events").json()["count"] == 0
    assert client.get("/alerts").json()["count"] == 0
