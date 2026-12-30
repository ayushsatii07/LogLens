"""LogLens agent: read log files and send new lines to POST /events.

Run from the repo root:

    LOGLENS_API_KEY=your-key python3 agent/agent.py

The agent reads the config file (agent/config.toml, or agent/config.example.toml
if config.toml is missing), parses new lines from each log file, sends them to
the API, and saves the file positions in agent/state.json. A restart continues
where it stopped, so old lines are not sent again.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
import tomllib
from datetime import datetime, timezone
from pathlib import Path

import httpx

HERE = Path(__file__).resolve().parent
DEFAULT_CONFIG = HERE / "config.toml"
EXAMPLE_CONFIG = HERE / "config.example.toml"
DEFAULT_STATE = HERE / "state.json"

# auth.log:  2026-12-29T10:15:02Z auth-1 203.0.113.7 POST /login 401 Failed login for admin
#            or, for lines without HTTP data:
#            2026-12-29T10:15:02Z auth-1 198.51.100.20 Session opened for ayush
AUTH_HTTP = re.compile(
    r"^(POST|GET|PUT|PATCH|DELETE|HEAD|OPTIONS) (/\S*) ([1-5]\d\d) (.*)$"
)

# web.log (nginx combined):
# 203.0.113.7 - - [29/Dec/2026:10:15:02 +0000] "POST /login HTTP/1.1" 401 512 "-" "curl/8.5.0"
WEB_LINE = re.compile(
    r'^(?P<ip>\S+) \S+ \S+ \[(?P<ts>[^\]]+)\] "(?P<method>[A-Z]+) (?P<path>\S+)'
    r'(?: [^"]*)?" (?P<status>\d{3}) (?P<size>\d+|-)'
)


def parse_ts(value: str) -> str:
    """Turn an ISO or nginx time into a UTC stamp like 2026-12-29T10:15:02Z."""
    if "T" in value:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    else:
        dt = datetime.strptime(value, "%d/%b/%Y:%H:%M:%S %z")
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_auth_line(line: str, default_source: str = "auth-1") -> dict | None:
    """Parse one auth.log line into an event. Return None if the line is bad."""
    parts = line.split(None, 3)
    if len(parts) < 3:
        return None
    ts_raw, source, ip = parts[0], parts[1] or default_source, parts[2]
    rest = parts[3].strip() if len(parts) > 3 else ""
    try:
        ts = parse_ts(ts_raw)
    except ValueError:
        return None
    method = path = status = None
    message = rest
    match = AUTH_HTTP.match(rest)
    if match:
        method, path = match.group(1), match.group(2)
        status = int(match.group(3))
        message = match.group(4).strip()
    return {
        "ts": ts,
        "source": source,
        "ip": ip,
        "method": method,
        "path": path,
        "status": status,
        "message": message,
        "raw": line.strip(),
    }


def parse_web_line(line: str, default_source: str = "web-1") -> dict | None:
    """Parse one nginx access log line into an event. Return None if bad."""
    match = WEB_LINE.match(line.strip())
    if not match:
        return None
    status = int(match.group("status"))
    method = match.group("method")
    path = match.group("path")
    try:
        ts = parse_ts(match.group("ts"))
    except ValueError:
        return None
    return {
        "ts": ts,
        "source": default_source,
        "ip": match.group("ip"),
        "method": method,
        "path": path,
        "status": status,
        "message": f"{method} {path} returned {status}",
        "raw": line.strip(),
    }


def source_for(name: str) -> str:
    """Default source name for a log file: auth.log -> auth-1, web.log -> web-1."""
    return f"{Path(name).stem}-1"


def parse_line(line: str, name: str, default_source: str | None = None) -> dict | None:
    """Pick the parser for a log file by its name. Return None if the line is bad."""
    source = default_source or source_for(name)
    if "web" in Path(name).stem.lower():
        return parse_web_line(line, source)
    return parse_auth_line(line, source)


def read_new_lines(path: Path, offset: int) -> tuple[list[str], int]:
    """Return complete new lines after offset, and the new byte offset.

    A last line without a newline is left for the next poll. If the file got
    shorter (log rotation or truncation), reading starts again from the top.
    """
    size = path.stat().st_size
    if size < offset:
        offset = 0
    with path.open("rb") as fh:
        fh.seek(offset)
        data = fh.read()
    cut = data.rfind(b"\n")
    if cut == -1:
        return [], offset
    chunk = data[: cut + 1]
    text = chunk.decode("utf-8", errors="replace")
    return text.splitlines(), offset + len(chunk)


def load_state(path: Path) -> dict:
    """Read the saved file positions. Missing or broken files mean start at 0."""
    try:
        data = json.loads(path.read_text())
    except (OSError, ValueError):
        return {"files": {}}
    files = data.get("files") if isinstance(data, dict) else None
    return {"files": files if isinstance(files, dict) else {}}


def save_state(path: Path, state: dict) -> None:
    """Write the file positions to disk in a safe way (write, then rename)."""
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(state, indent=2, sort_keys=True) + "\n")
    tmp.replace(path)


def send_events(client: httpx.Client, api_url: str, api_key: str, events: list[dict]):
    """Send events to POST /events. Raise on a network or HTTP error."""
    url = api_url.rstrip("/") + "/events"
    resp = client.post(url, json=events, headers={"X-API-Key": api_key})
    resp.raise_for_status()
    return resp.json()


def run_once(
    client: httpx.Client,
    *,
    api_url: str,
    api_key: str,
    files: dict[str, Path],
    state_path: Path,
    state: dict | None = None,
) -> dict:
    """Read new lines from each file, send them, then save the file positions.

    The state is saved only after a good send. If the API is down or the key is
    wrong, the next poll tries the same lines again.
    """
    if state is None:
        state = load_state(state_path)

    events: list[dict] = []
    new_offsets: dict[str, int] = {}
    skipped = 0
    for name, path in files.items():
        if not path.exists():
            print(f"warning: log file not found: {path}", file=sys.stderr)
            continue
        lines, new_offset = read_new_lines(path, int(state["files"].get(name, 0)))
        new_offsets[name] = new_offset
        for line in lines:
            event = parse_line(line, name)
            if event is None:
                skipped += 1
                continue
            events.append(event)

    sent = 0
    if events:
        send_events(client, api_url, api_key, events)
        sent = len(events)

    state["files"].update(new_offsets)
    save_state(state_path, state)
    return {"sent": sent, "skipped": skipped, "offsets": new_offsets}


def load_config(path: Path) -> dict:
    """Read the TOML config and fill in defaults."""
    with path.open("rb") as fh:
        cfg = tomllib.load(fh)
    base = path.parent
    log_dir = Path(cfg.get("log_dir", "../sample-logs")).expanduser()
    if not log_dir.is_absolute():
        log_dir = (base / log_dir).resolve()
    names = cfg.get("files", ["auth.log", "web.log"])
    return {
        "api_url": cfg.get("api_url", "http://localhost:8000"),
        "api_key": cfg.get("api_key", ""),
        "poll_seconds": float(cfg.get("poll_seconds", 5)),
        "files": {name: log_dir / name for name in names},
        "state_path": Path(cfg.get("state_file", DEFAULT_STATE)).expanduser(),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="LogLens agent: send new log lines to the API.")
    parser.add_argument("--config", type=Path, help="path to config.toml")
    parser.add_argument("--state", type=Path, help="path to the state file")
    parser.add_argument("--once", action="store_true", help="read and send one batch, then exit")
    args = parser.parse_args(argv)

    config_path = args.config or (DEFAULT_CONFIG if DEFAULT_CONFIG.exists() else EXAMPLE_CONFIG)
    cfg = load_config(config_path)
    # The environment variable wins over the config file.
    import os

    api_key = os.environ.get("LOGLENS_API_KEY") or cfg["api_key"]
    if not api_key or api_key == "change-me":
        print("error: set LOGLENS_API_KEY or api_key in agent/config.toml", file=sys.stderr)
        return 2
    state_path = args.state or cfg["state_path"]

    print(
        f"LogLens agent -> {cfg['api_url']} | files: "
        + ", ".join(str(p) for p in cfg["files"].values())
    )
    with httpx.Client(timeout=10) as client:
        while True:
            try:
                result = run_once(
                    client,
                    api_url=cfg["api_url"],
                    api_key=api_key,
                    files=cfg["files"],
                    state_path=state_path,
                )
            except httpx.HTTPError as exc:
                print(f"send failed: {exc}", file=sys.stderr)
                if args.once:
                    return 1
            else:
                if result["sent"] or result["skipped"]:
                    print(
                        f"sent {result['sent']} events"
                        + (f", skipped {result['skipped']} bad lines" if result["skipped"] else "")
                    )
                if args.once:
                    return 0
            time.sleep(cfg["poll_seconds"])


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        raise SystemExit(0)
