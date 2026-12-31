"""LogLens API entry point."""

from contextlib import asynccontextmanager

from fastapi import FastAPI

from . import alerts, auth, cors, ingest, stats
from .db import init_db


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    yield


app = FastAPI(title="LogLens", version="0.1.1", lifespan=lifespan)
app.middleware("http")(cors.cors_middleware)

app.include_router(auth.router)
app.include_router(ingest.router)
app.include_router(alerts.router)
app.include_router(stats.router)


@app.get("/health")
def health() -> dict:
    """Tell a caller that the API is up."""
    return {"ok": True}
