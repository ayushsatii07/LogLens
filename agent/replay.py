"""Replay the sample logs to the API so the dashboard shows alerts in ~10 s.

Run from the repo root:

    LOGLENS_API_KEY=your-key python3 agent/replay.py

    LOGLENS_API_KEY=your-key python3 agent/replay.py \\
        --api-url https://loglens-api.onrender.com --loop

The script reads sample-logs/auth.log and sample-logs/web.log, moves and scales
the event times so the whole log fits in the newest 20 minutes, and sends the
200 events in batches placed at the quiet gaps of the log, over about 10
seconds. A burst of lines stays in one batch, so the rules fire. The three
alerts (brute_force, server_errors, scanner) then open on the dashboard.
"""

from __future__ import annotations

import argparse
import importlib.util
import os
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx

HERE = Path(__file__).resolve().parent
SAMPLE_LOGS = HERE.parent / "sample-logs"


def _load_agent():
    """Load agent.py from the same folder, so its parsers are reused."""
    spec = importlib.util.spec_from_file_location("loglens_agent", HERE / "agent.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


agent = _load_agent()


def parse_ts(value: str) -> datetime:
    """Turn a UTC stamp like 2026-12-29T10:15:02Z into a datetime."""
    return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(timezone.utc)


def format_ts(dt: datetime) -> str:
    """Turn a datetime into a UTC stamp like 2026-12-29T10:15:02Z."""
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def load_events(logs_dir: Path, names: tuple[str, ...] = ("auth.log", "web.log")) -> list[dict]:
    """Parse every line of the sample logs into events, oldest first."""
    events: list[dict] = []
    for name in names:
        path = logs_dir / name
        if not path.exists():
            raise FileNotFoundError(f"log file not found: {path}")
        for line in path.read_text().splitlines():
            event = agent.parse_line(line, name)
            if event is not None:
                events.append(event)
    events.sort(key=lambda ev: parse_ts(ev["ts"]))
    return events


def fit_events(events: list[dict], now: datetime, span_seconds: float = 20 * 60) -> list[dict]:
    """Move the event times so the newest lands on `now` and the log fits in
    the newest `span_seconds` seconds. Gaps shrink in the same ratio, so the
    order and the bursts stay the same. Raw lines are not changed.
    """
    if not events:
        return []
    times = [parse_ts(ev["ts"]) for ev in events]
    first, last = times[0], times[-1]
    total = (last - first).total_seconds()
    scale = span_seconds / total if total > span_seconds > 0 else 1.0
    end = now.astimezone(timezone.utc).replace(microsecond=0)
    fitted: list[dict] = []
    for ev, t in zip(events, times):
        left = (total - (t - first).total_seconds()) * scale
        item = dict(ev)
        item["ts"] = format_ts(end - timedelta(seconds=left))
        fitted.append(item)
    return fitted


def plan_batches(events: list[dict], seconds: float = 10) -> list[tuple[int, list[dict]]]:
    """Split the events into batches at the widest quiet gaps in the log, so a
    burst of lines stays in one batch and the rules fire. Spread the batches
    over about `seconds`. Returns (delay in seconds, events) pairs.
    """
    if not events:
        return []
    times = [parse_ts(ev["ts"]) for ev in events]
    gaps = [(times[i + 1] - times[i]).total_seconds() for i in range(len(times) - 1)]
    wanted = max(1, int(seconds))
    cuts = sorted(sorted(range(len(gaps)), key=lambda i: gaps[i], reverse=True)[:wanted])
    bounds = sorted({0, len(events), *(i + 1 for i in cuts)})
    chunks = [events[a:b] for a, b in zip(bounds, bounds[1:])]
    if len(chunks) == 1:
        return [(0, chunks[0])]
    return [
        (int(round(k * seconds / (len(chunks) - 1))), chunk)
        for k, chunk in enumerate(chunks)
    ]


def replay(
    client: httpx.Client,
    *,
    api_url: str,
    api_key: str,
    events: list[dict],
    seconds: float = 10,
    sleep=time.sleep,
    clock=time.monotonic,
    progress=None,
) -> dict:
    """Send the events in batches over about `seconds`. Raise on an HTTP error."""
    batches = plan_batches(events, seconds)
    start = clock()
    sent = 0
    for slot, batch in batches:
        wait = slot - (clock() - start)
        if wait > 0:
            sleep(wait)
        agent.send_events(client, api_url, api_key, batch)
        sent += len(batch)
        if progress is not None:
            progress(sent, len(events))
    return {"sent": sent, "batches": len(batches)}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Replay the sample logs to the LogLens API.")
    parser.add_argument("--api-url", help="API base URL (default: api_url from the agent config)")
    parser.add_argument("--api-key", help="API key (default: LOGLENS_API_KEY or api_key from the agent config)")
    parser.add_argument("--logs-dir", type=Path, default=SAMPLE_LOGS, help="folder with auth.log and web.log")
    parser.add_argument("--seconds", type=float, default=10.0, help="how long one replay takes (default 10)")
    parser.add_argument("--span-minutes", type=float, default=20.0, help="the log fits in the newest N minutes (default 20)")
    parser.add_argument("--loop", action="store_true", help="replay again and again")
    parser.add_argument("--pause", type=float, default=5.0, help="seconds to wait between replays with --loop (default 5)")
    parser.add_argument("--config", type=Path, help="path to the agent config.toml")
    args = parser.parse_args(argv)

    config_path = args.config or (agent.DEFAULT_CONFIG if agent.DEFAULT_CONFIG.exists() else agent.EXAMPLE_CONFIG)
    cfg = agent.load_config(config_path)
    api_url = args.api_url or cfg["api_url"]
    api_key = args.api_key or os.environ.get("LOGLENS_API_KEY") or cfg["api_key"]
    if not api_key or api_key == "change-me":
        print("error: set LOGLENS_API_KEY or pass --api-key", file=sys.stderr)
        return 2
    try:
        raw_events = load_events(args.logs_dir)
    except FileNotFoundError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    if not raw_events:
        print("error: the sample logs have no events", file=sys.stderr)
        return 2

    print(f"LogLens replay -> {api_url} | {len(raw_events)} events in {args.seconds:g} s")

    def show(sent: int, total: int) -> None:
        print(f"  sent {sent}/{total} events")

    with httpx.Client(timeout=10) as client:
        while True:
            events = fit_events(
                raw_events,
                now=datetime.now(timezone.utc),
                span_seconds=args.span_minutes * 60,
            )
            try:
                result = replay(
                    client,
                    api_url=api_url,
                    api_key=api_key,
                    events=events,
                    seconds=args.seconds,
                    progress=show,
                )
            except httpx.HTTPError as exc:
                print(f"send failed: {exc}", file=sys.stderr)
                return 1
            print(f"done: sent {result['sent']} events in {result['batches']} batches")
            if not args.loop:
                return 0
            time.sleep(args.pause)


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        raise SystemExit(0)
