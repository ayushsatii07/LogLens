"""LogLens API entry point.

Task 1: only the health route. More routes come in later tasks.
"""

from fastapi import FastAPI

app = FastAPI(title="LogLens", version="0.1.0")


@app.get("/health")
def health() -> dict:
    """Tell a caller that the API is up."""
    return {"ok": True}
