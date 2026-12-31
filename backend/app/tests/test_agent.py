"""Tests for the LogLens agent (agent/agent.py) and the sample logs."""

import importlib.util
from datetime import datetime
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from app.main import app

ROOT = Path(__file__).resolve().parents[3]
AGENT_PATH = ROOT / "agent" / "agent.py"
SAMPLE_LOGS = ROOT / "sample-logs"
KEY = "agent-test-key"


def load_agent():
    spec = importlib.util.spec_from_file_location("loglens_agent", AGENT_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


agent = load_agent()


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


def run(client, files, state_path, key=KEY, state=None):
    return agent.run_once(
        client,
        api_url="http://testserver",
        api_key=key,
        files=files,
        state_path=state_path,
        state=state,
    )


def test_parse_auth_line_with_http_data():
    raw = "2026-12-29T10:15:02Z auth-1 203.0.113.7 POST /login 401 Failed login for admin"
    ev = agent.parse_line(raw, "auth.log")
    assert ev == {
        "ts": "2026-12-29T10:15:02Z",
        "source": "auth-1",
        "ip": "203.0.113.7",
        "method": "POST",
        "path": "/login",
        "status": 401,
        "message": "Failed login for admin",
        "raw": raw,
    }


def test_parse_auth_line_without_http_data():
    raw = "2026-12-29T10:17:30Z auth-1 198.51.100.20 Session opened for ayush"
    ev = agent.parse_line(raw, "auth.log")
    assert ev["ts"] == "2026-12-29T10:17:30Z"
    assert ev["source"] == "auth-1"
    assert ev["ip"] == "198.51.100.20"
    assert ev["method"] is None
    assert ev["path"] is None
    assert ev["status"] is None
    assert ev["message"] == "Session opened for ayush"
    assert ev["raw"] == raw


def test_parse_web_line_and_convert_time_to_utc():
    raw = (
        '203.0.113.7 - - [29/Dec/2026:15:45:02 +0530] "GET /pricing HTTP/1.1" 200 512 '
        '"-" "Mozilla/5.0"'
    )
    ev = agent.parse_line(raw, "web.log")
    assert ev["ts"] == "2026-12-29T10:15:02Z"
    assert ev["source"] == "web-1"
    assert ev["ip"] == "203.0.113.7"
    assert ev["method"] == "GET"
    assert ev["path"] == "/pricing"
    assert ev["status"] == 200
    assert ev["message"] == "GET /pricing returned 200"
    assert ev["raw"] == raw


def test_bad_lines_return_none():
    assert agent.parse_line("this is not a log line", "auth.log") is None
    assert agent.parse_line("not a web line", "web.log") is None
    assert agent.parse_line("", "auth.log") is None


def test_sample_logs_parse_and_auth_log_has_a_brute_force_burst():
    for name in ("auth.log", "web.log"):
        lines = (SAMPLE_LOGS / name).read_text().splitlines()
        assert 90 <= len(lines) <= 130, name
        events = [agent.parse_line(line, name) for line in lines]
        assert all(ev is not None for ev in events), name
        assert all(ev["raw"] for ev in events), name

    auth = [agent.parse_line(line, "auth.log") for line in (SAMPLE_LOGS / "auth.log").read_text().splitlines()]
    failed = [
        ev
        for ev in auth
        if ev["ip"] == "203.0.113.7" and ev["path"] == "/login" and ev["status"] == 401
    ]
    assert len(failed) == 7
    times = [datetime.fromisoformat(ev["ts"].replace("Z", "+00:00")) for ev in failed]
    assert (max(times) - min(times)).total_seconds() <= 60

    web = [agent.parse_line(line, "web.log") for line in (SAMPLE_LOGS / "web.log").read_text().splitlines()]
    assert any(ev["status"] >= 500 for ev in web)
    assert any(ev["status"] == 404 for ev in web)


def test_agent_sends_new_lines_once_and_survives_restart(client, tmp_path):
    logs = tmp_path / "logs"
    logs.mkdir()
    auth = logs / "auth.log"
    web = logs / "web.log"
    auth.write_text(
        "2026-12-29T10:15:02Z auth-1 203.0.113.7 POST /login 401 Failed login for admin\n"
        "2026-12-29T10:15:08Z auth-1 203.0.113.7 POST /login 401 Failed login for admin\n"
    )
    web.write_text(
        '203.0.113.5 - - [29/Dec/2026:10:16:00 +0000] "GET / HTTP/1.1" 200 512 "-" "curl/8.5.0"\n'
    )
    files = {"auth.log": auth, "web.log": web}
    state_path = tmp_path / "state.json"

    # First run sends all 3 lines.
    assert run(client, files, state_path)["sent"] == 3
    body = client.get("/events").json()
    assert body["count"] == 3
    assert state_path.exists()

    # Second run with no new lines sends nothing.
    assert run(client, files, state_path)["sent"] == 0
    assert client.get("/events").json()["count"] == 3

    # A restart loads the saved positions from disk and still sends nothing.
    saved = agent.load_state(state_path)
    assert saved["files"]["auth.log"] == auth.stat().st_size
    assert saved["files"]["web.log"] == web.stat().st_size
    assert run(client, files, state_path, state=saved)["sent"] == 0
    assert client.get("/events").json()["count"] == 3

    # New lines are sent once, and old lines are not sent again.
    with auth.open("a") as fh:
        fh.write("2026-12-29T10:16:30Z auth-1 198.51.100.20 Session opened for ayush\n")
    assert run(client, files, state_path)["sent"] == 1
    body = client.get("/events").json()
    assert body["count"] == 4
    assert body["events"][0]["message"] == "Session opened for ayush"
    assert run(client, files, state_path)["sent"] == 0
    assert client.get("/events").json()["count"] == 4


def test_agent_waits_for_a_complete_line(client, tmp_path):
    logs = tmp_path / "logs"
    logs.mkdir()
    auth = logs / "auth.log"
    auth.write_text("2026-12-29T10:15:02Z auth-1 203.0.113.7 POST /login 401 Failed")
    files = {"auth.log": auth}
    state_path = tmp_path / "state.json"

    # No newline yet: nothing is sent.
    assert run(client, files, state_path)["sent"] == 0
    assert client.get("/events").json()["count"] == 0

    with auth.open("a") as fh:
        fh.write(" login for admin\n")
    assert run(client, files, state_path)["sent"] == 1
    row = client.get("/events").json()["events"][0]
    assert row["message"] == "Failed login for admin"
    assert row["raw"].endswith("Failed login for admin")


def test_agent_bad_line_is_skipped_and_not_retried(client, tmp_path):
    logs = tmp_path / "logs"
    logs.mkdir()
    auth = logs / "auth.log"
    auth.write_text(
        "garbage line\n"
        "2026-12-29T10:15:02Z auth-1 203.0.113.7 POST /login 401 Failed login for admin\n"
    )
    files = {"auth.log": auth}
    state_path = tmp_path / "state.json"

    first = run(client, files, state_path)
    assert first["sent"] == 1
    assert first["skipped"] == 1
    second = run(client, files, state_path)
    assert second["sent"] == 0
    assert second["skipped"] == 0
    assert client.get("/events").json()["count"] == 1


def test_agent_keeps_state_when_send_fails(client, tmp_path):
    logs = tmp_path / "logs"
    logs.mkdir()
    auth = logs / "auth.log"
    auth.write_text("2026-12-29T10:15:02Z auth-1 203.0.113.7 POST /login 401 Failed login for admin\n")
    files = {"auth.log": auth}
    state_path = tmp_path / "state.json"

    with pytest.raises(httpx.HTTPStatusError):
        run(client, files, state_path, key="wrong-key")
    assert client.get("/events").json()["count"] == 0
    assert not state_path.exists()

    # With the right key the same line is sent.
    assert run(client, files, state_path)["sent"] == 1
    assert client.get("/events").json()["count"] == 1
