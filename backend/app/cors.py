"""CORS for a frontend on another origin (Task 10).

Set LOGLENS_CORS_ORIGINS to a comma-separated list of allowed origins, for
example https://loglens-web.onrender.com. If it is empty, cross-origin calls
are not allowed. The middleware reads the setting on each request.
"""

import os

from starlette.requests import Request
from starlette.responses import Response

ALLOW_METHODS = "GET, POST, OPTIONS"
ALLOW_HEADERS = "Content-Type, X-API-Key"
PREFLIGHT_MAX_AGE = "600"


def allowed_origins() -> list[str]:
    """Return the origins from LOGLENS_CORS_ORIGINS, without trailing slashes."""
    raw = os.environ.get("LOGLENS_CORS_ORIGINS", "")
    return [item.strip().rstrip("/") for item in raw.split(",") if item.strip()]


def is_allowed(origin: str) -> bool:
    """True when the origin is in the allowed list. An empty origin is not allowed."""
    return bool(origin) and origin.rstrip("/") in allowed_origins()


async def cors_middleware(request: Request, call_next):
    """Add CORS headers for allowed origins and answer preflight requests."""
    origin = request.headers.get("origin", "")
    allowed = is_allowed(origin)

    if allowed and request.method == "OPTIONS" and "access-control-request-method" in request.headers:
        return Response(
            status_code=204,
            headers={
                "Access-Control-Allow-Origin": origin,
                "Access-Control-Allow-Credentials": "true",
                "Access-Control-Allow-Methods": ALLOW_METHODS,
                "Access-Control-Allow-Headers": ALLOW_HEADERS,
                "Access-Control-Max-Age": PREFLIGHT_MAX_AGE,
                "Vary": "Origin",
            },
        )

    response = await call_next(request)
    if allowed:
        response.headers["Access-Control-Allow-Origin"] = origin
        response.headers["Access-Control-Allow-Credentials"] = "true"
        response.headers["Vary"] = "Origin"
    return response
