"""The agent's service: it starts dispatches and evaluations for the backend, one run
at a time, and picks a claim back up after a handler's sign-off.

`npm run dev` starts it on port 8002 with the environment from `.env`. When it starts,
any dispatch or evaluation a stop left running is marked as stopped; the next
dispatch carries on the queue's claims, and never an evaluation's copies.
"""

import os
import threading
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from typing import Literal

import httpx
from fastapi import BackgroundTasks, FastAPI, HTTPException
from pydantic import BaseModel, Field

from agent import dispatcher, graph, harness, main, tools
from agent.harness import ClaimModel

MOST_AT_ONCE = 25
BACKEND_WAIT_SECONDS = 60
BUSY = "A dispatch or an evaluation is already running."


def default_model(_: str) -> None:
    """Every claim agent uses the model from main.model(); tests put in stubs."""


claim_model: ClaimModel = default_model
running = threading.Lock()
resuming: set[str] = set()


def stop_leftover_runs(started_before: str) -> None:
    """Mark as stopped the runs left running when the service stopped, once the
    backend answers."""
    for _ in range(BACKEND_WAIT_SECONDS):
        try:
            with tools.backend() as client:
                client.post(
                    "/api/runs/stop", json={"started_before": started_before}
                ).raise_for_status()
        except httpx.TransportError:
            time.sleep(1)
        else:
            return


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    """Open the pool of connections at the start, so the first claim doesn't wait
    for it, and mark the runs a stop left running as stopped."""
    started = datetime.now(UTC).isoformat(timespec="seconds")
    if os.getenv("DATABASE_URL"):
        graph.connections()
    threading.Thread(target=stop_leftover_runs, args=(started,), daemon=True).start()
    yield


app = FastAPI(title="UnderCover Agent", lifespan=lifespan)


class NewDispatch(BaseModel):
    n: int = Field(ge=1, le=MOST_AT_ONCE)


class Started(BaseModel):
    n: int


class NewEvaluation(BaseModel):
    eval_set: Literal["evaluation", "held_out"]
    tiny: bool
    n: int = Field(ge=1, le=MOST_AT_ONCE)


def run_dispatch(n: int) -> None:
    """Work the claims with up to n claim agents at once, then let another run start."""
    try:
        for line in dispatcher.dispatch(n, claim_model, resuming):
            print(line, flush=True)
    finally:
        running.release()
        main.flush_traces()


def run_evaluation(new: NewEvaluation) -> None:
    """Work an evaluation's copies with up to N claim agents at once, then let
    another run start."""
    try:
        for line in dispatcher.evaluate(new.eval_set, new.tiny, new.n, claim_model):
            print(line, flush=True)
    finally:
        running.release()
        main.flush_traces()


def resume(claim_id: str) -> None:
    """Carry on with a claim whose thread is paused for a sign-off. If it isn't
    paused yet, the running graph finds the sign-off itself. A dispatch leaves the
    claim alone meanwhile."""
    resuming.add(claim_id)
    try:
        line = harness.carry_on_one(
            claim_id, claim_model(claim_id), only_after_sign_off=True
        )
        print(line, flush=True)
    finally:
        resuming.discard(claim_id)
        main.flush_traces()


@app.get("/health", operation_id="health")
def health() -> dict[str, str]:
    """Check that the agent's service is running."""
    return {"status": "ok"}


@app.post("/dispatches", operation_id="start_dispatch", status_code=202)
def start_dispatch(new: NewDispatch, background: BackgroundTasks) -> Started:
    """Start a dispatch with up to N claim agents at once, unless a run is going."""
    if not running.acquire(blocking=False):
        raise HTTPException(409, BUSY)
    background.add_task(run_dispatch, new.n)
    return Started(n=new.n)


@app.post("/evaluations", operation_id="start_evaluation", status_code=202)
def start_evaluation(new: NewEvaluation, background: BackgroundTasks) -> NewEvaluation:
    """Start an evaluation of a labelled set with up to N claim agents at once, unless
    a run is going."""
    if not running.acquire(blocking=False):
        raise HTTPException(409, BUSY)
    background.add_task(run_evaluation, new)
    return new


@app.post("/claims/{claim_id}/resume", operation_id="resume_claim", status_code=202)
def resume_claim(claim_id: str, background: BackgroundTasks) -> dict[str, str]:
    """Pick a claim back up after a handler's sign-off, without waiting for it."""
    background.add_task(resume, claim_id)
    return {"claim_id": claim_id}
