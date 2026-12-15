"""The agent's service: the backend tells it when a handler signs off a payout, and it
picks that claim back up from where its thread paused and pays it.

`npm run dev` starts it on port 8002 with the environment from `.env`.
"""

import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import BackgroundTasks, FastAPI
from langchain_core.language_models import BaseChatModel

from agent import graph, harness, main


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    """Open the pool of connections at the start, so the first sign-off doesn't
    wait for it."""
    if os.getenv("DATABASE_URL"):
        graph.connections()
    yield


app = FastAPI(title="UnderCover Agent", lifespan=lifespan)
claim_model: BaseChatModel | None = None


def resume(claim_id: str) -> None:
    """Carry on with a claim whose thread is paused for a sign-off. If it isn't
    paused yet, the running graph finds the sign-off itself."""
    print(
        harness.carry_on_one(claim_id, claim_model, only_after_sign_off=True),
        flush=True,
    )
    main.flush_traces()


@app.get("/health", operation_id="health")
def health() -> dict[str, str]:
    """Check that the agent's service is running."""
    return {"status": "ok"}


@app.post("/claims/{claim_id}/resume", operation_id="resume_claim", status_code=202)
def resume_claim(claim_id: str, background: BackgroundTasks) -> dict[str, str]:
    """Pick a claim back up after a handler's sign-off, without waiting for it."""
    background.add_task(resume, claim_id)
    return {"claim_id": claim_id}
