"""Data shapes (Pydantic): Event and Alert."""

from datetime import datetime, timezone

from pydantic import BaseModel, Field


def to_utc_iso(value: datetime) -> str:
    """Turn a datetime into a UTC text stamp like 2026-12-29T10:15:02Z."""
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class EventIn(BaseModel):
    """One log line sent by the agent."""

    ts: datetime
    source: str = ""
    ip: str | None = None
    method: str | None = None
    path: str | None = None
    status: int | None = Field(default=None, ge=100, le=599)
    message: str = ""
    raw: str = ""
