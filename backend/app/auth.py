"""API key check for agents (Task 2) and dashboard login (Task 9)."""

import os
import secrets

from fastapi import Header, HTTPException


def require_api_key(x_api_key: str | None = Header(default=None, alias="X-API-Key")) -> None:
    """Allow the request only when X-API-Key matches LOGLENS_API_KEY.

    If LOGLENS_API_KEY is not set, every request is refused.
    """
    expected = os.environ.get("LOGLENS_API_KEY", "")
    if not expected or not x_api_key or not secrets.compare_digest(x_api_key, expected):
        raise HTTPException(status_code=401, detail="Invalid or missing API key")
