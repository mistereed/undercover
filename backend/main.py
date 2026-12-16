"""The UnderCover backend."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from backend import (
    auth,
    claims,
    configurations,
    evaluations,
    round_results,
    rounds,
    runs,
    settings,
)
from backend.seed import seed_if_missing


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    seed_if_missing()
    yield


app = FastAPI(title="UnderCover", lifespan=lifespan)
for part in (
    auth,
    settings,
    configurations,
    claims,
    runs,
    evaluations,
    rounds,
    round_results,
):
    app.include_router(part.router)


@app.get("/api/health", operation_id="health")
def health() -> dict[str, str]:
    """Check that the backend is running."""
    return {"status": "ok"}
