"""API key for agents (Task 2) and dashboard login with a session cookie (Task 9)."""

import hashlib
import hmac
import os
import secrets
import time

from fastapi import APIRouter, Cookie, Depends, Header, HTTPException, Response
from pydantic import BaseModel

SESSION_COOKIE = "loglens_session"
SESSION_TTL_SECONDS = 12 * 60 * 60

router = APIRouter(prefix="/auth", tags=["auth"])


def require_api_key(x_api_key: str | None = Header(default=None, alias="X-API-Key")) -> None:
    """Allow the request only when X-API-Key matches LOGLENS_API_KEY.

    If LOGLENS_API_KEY is not set, every request is refused.
    """
    expected = os.environ.get("LOGLENS_API_KEY", "")
    if not expected or not x_api_key or not secrets.compare_digest(x_api_key, expected):
        raise HTTPException(status_code=401, detail="Invalid or missing API key")


def _login_setup() -> tuple[str, str]:
    """Return (user, password) from the environment. Refuse if not set up."""
    user = os.environ.get("LOGLENS_USER", "")
    password = os.environ.get("LOGLENS_PASSWORD", "")
    if not user or not password or password == "change-me":
        raise HTTPException(
            status_code=503,
            detail="Login is not set up. Set LOGLENS_USER and LOGLENS_PASSWORD.",
        )
    return user, password


def _secret() -> bytes:
    """Key for the cookie signature. Use LOGLENS_SESSION_SECRET if set."""
    secret = os.environ.get("LOGLENS_SESSION_SECRET", "")
    if not secret:
        secret = "loglens:" + os.environ.get("LOGLENS_PASSWORD", "")
    return secret.encode()


def make_session(username: str, now: int | None = None) -> str:
    """Make a signed cookie value: user:expires:signature."""
    expires = int(time.time() if now is None else now) + SESSION_TTL_SECONDS
    payload = f"{username}:{expires}"
    sig = hmac.new(_secret(), payload.encode(), hashlib.sha256).hexdigest()
    return f"{payload}:{sig}"


def read_session(token: str | None) -> str | None:
    """Return the user name from a good cookie, or None."""
    if not token:
        return None
    parts = token.rsplit(":", 2)
    if len(parts) != 3:
        return None
    username, expires, sig = parts
    payload = f"{username}:{expires}"
    expected = hmac.new(_secret(), payload.encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(sig, expected):
        return None
    try:
        if int(expires) < int(time.time()):
            return None
    except ValueError:
        return None
    if username != os.environ.get("LOGLENS_USER", ""):
        return None
    return username


def require_user(
    loglens_session: str | None = Cookie(default=None, alias=SESSION_COOKIE),
) -> str:
    """Allow the request only with a good session cookie. Returns the user name."""
    user = read_session(loglens_session)
    if user is None:
        raise HTTPException(status_code=401, detail="Not logged in")
    return user


def cookie_flags() -> tuple[str, bool]:
    """Return the SameSite value and the Secure flag for the session cookie.

    LOGLENS_COOKIE_SAMESITE=lax (default) is for a page on the same origin or
    the same site. Use none for a page on another site: the cookie then has the
    Secure flag and needs HTTPS. LOGLENS_COOKIE_SECURE=1 forces Secure with lax.
    """
    samesite = os.environ.get("LOGLENS_COOKIE_SAMESITE", "lax").strip().lower()
    if samesite not in ("lax", "strict", "none"):
        samesite = "lax"
    secure = samesite == "none" or os.environ.get("LOGLENS_COOKIE_SECURE", "").strip() == "1"
    return samesite, secure


class LoginIn(BaseModel):
    username: str
    password: str


@router.post("/login")
def login(payload: LoginIn, response: Response):
    """Check the user and password, then set the session cookie."""
    expected_user, expected_password = _login_setup()
    ok_user = secrets.compare_digest(payload.username.encode(), expected_user.encode())
    ok_password = secrets.compare_digest(payload.password.encode(), expected_password.encode())
    if not (ok_user and ok_password):
        raise HTTPException(status_code=401, detail="Wrong username or password")
    samesite, secure = cookie_flags()
    response.set_cookie(
        SESSION_COOKIE,
        make_session(expected_user),
        max_age=SESSION_TTL_SECONDS,
        httponly=True,
        samesite=samesite,
        secure=secure,
        path="/",
    )
    return {"ok": True, "user": expected_user}


@router.post("/logout")
def logout(response: Response):
    """Clear the session cookie."""
    samesite, secure = cookie_flags()
    response.delete_cookie(SESSION_COOKIE, path="/", samesite=samesite, secure=secure)
    return {"ok": True}


@router.get("/me")
def me(user: str = Depends(require_user)):
    """Tell the page who is logged in."""
    return {"user": user}
