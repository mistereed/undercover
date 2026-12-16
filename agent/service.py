"""The agent's service: it starts dispatches, evaluations and the improver's rounds for
the backend, one at a time, and picks a claim back up after a handler's sign-off.

`npm run dev` starts it on port 8002 with the environment from `.env`. When it starts,
any dispatch, evaluation or round a stop left working is marked as stopped; the next
dispatch carries on the queue's claims, and never an evaluation's copies. A round
waiting for a handler stays waiting.
"""

import logging
import os
import threading
import time
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager, suppress
from datetime import UTC, datetime
from typing import Literal
from uuid import uuid4

import httpx
from fastapi import BackgroundTasks, FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from langchain_core.language_models import BaseChatModel
from pydantic import BaseModel, Field

from agent import dispatcher, graph, harness, improver, improver_api, main, tools
from agent.harness import ClaimModel
from agent.improver_api import RefusedError, RoundClosedError, RoundWork

log = logging.getLogger(__name__)

MOST_AT_ONCE = 25
BACKEND_WAIT_SECONDS = 60
FAILED = (
    "Something went wrong while the improver was working, so the round stopped. Start "
    "a round to try again, and tell IT if it happens twice."
)
LEFTOVERS = "stop-leftover-runs"


class OneAtATime:
    """The rule that one dispatch, evaluation or stretch of the improver's work runs
    at a time. It knows what is running, so a refusal can say so."""

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.what = ""

    def take(self, what: str) -> None:
        """Start some work, or refuse, saying what is running."""
        with self.lock:
            if self.what:
                raise HTTPException(409, self.what)
            self.what = what

    def release(self) -> None:
        """Let the next work start."""
        self.what = ""


def default_model(_: str) -> None:
    """Every claim agent uses the model of its version; tests put in stubs."""


claim_model: ClaimModel = default_model
improver_model: BaseChatModel | None = None
running = OneAtATime()
resuming: set[str] = set()


def stop_leftover_runs(started_before: str) -> None:
    """Mark as stopped the runs and the round left working when the service stopped,
    once the backend answers."""
    for _ in range(BACKEND_WAIT_SECONDS):
        try:
            with tools.backend() as client:
                for path in ("/api/runs/stop", f"{improver_api.ROUNDS}/stop"):
                    client.post(
                        path, json={"started_before": started_before}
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
    threading.Thread(
        target=stop_leftover_runs, args=(started,), daemon=True, name=LEFTOVERS
    ).start()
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


class NewRound(BaseModel):
    handler_id: str


class RoundStarted(BaseModel):
    round_id: int


class Answer(BaseModel):
    """A handler's answer to a round's proposal."""

    handler_id: str
    approved: bool
    reason: str


class StoppedRound(BaseModel):
    thread_id: str


@app.exception_handler(RefusedError)
def pass_on(_: Request, refusal: Exception) -> JSONResponse:
    """Pass on the backend's refusal."""
    assert isinstance(refusal, RefusedError)  # noqa: S101 - tells the type checker
    return JSONResponse({"detail": refusal.detail}, status_code=refusal.status)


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


def work_round(work: RoundWork, stretch: Callable[[], None]) -> None:
    """Do a stretch of the improver's work, then let another run start. A round that
    was stopped meanwhile starts nothing more, and one that fails is stopped."""
    try:
        stretch()
    except RoundClosedError:
        improver.clear_progress(work)
    except Exception:
        log.exception("Round %s failed", work["round_id"])
        with suppress(RoundClosedError):
            improver_api.finish_round(work["round_id"], stopped=True, note=FAILED)
        improver.clear_progress(work)
    finally:
        running.release()
        main.flush_traces()


def working(round_id: int) -> str:
    """Say that a round's improver is working."""
    return f"Round {round_id}'s improver is working."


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
    running.take("A dispatch is running.")
    background.add_task(run_dispatch, new.n)
    return Started(n=new.n)


@app.post("/evaluations", operation_id="start_evaluation", status_code=202)
def start_evaluation(new: NewEvaluation, background: BackgroundTasks) -> NewEvaluation:
    """Start an evaluation of a labelled set with up to N claim agents at once, unless
    a run is going."""
    running.take("An evaluation is running.")
    background.add_task(run_evaluation, new)
    return new


@app.post("/rounds", operation_id="start_round", status_code=202)
def start_round(new: NewRound, background: BackgroundTasks) -> RoundStarted:
    """Start a round of the improver for a handler, unless a run is going."""
    running.take("The improver is starting a round.")
    try:
        thread_id = f"round-{uuid4().hex[:8]}"
        work = improver_api.open_round(thread_id, new.handler_id)
    except Exception:
        running.release()
        raise
    running.what = working(work["round_id"])
    background.add_task(
        work_round, work, lambda: improver.start(work, improver_model, claim_model)
    )
    return RoundStarted(round_id=work["round_id"])


@app.post(
    "/rounds/{round_id}/decision", operation_id="decide_proposal", status_code=202
)
def decide_proposal(
    round_id: int, answer: Answer, background: BackgroundTasks
) -> RoundStarted:
    """Record a handler's approval or rejection and carry the round on with it,
    unless a run is going."""
    running.take(working(round_id))
    try:
        work = improver_api.get_round_work(round_id)
        improver_api.record_decision(round_id, **answer.model_dump())
    except Exception:
        running.release()
        raise
    background.add_task(
        work_round,
        work,
        lambda: improver.carry_on(
            work, answer.approved, answer.reason, improver_model, claim_model
        ),
    )
    return RoundStarted(round_id=round_id)


@app.post("/rounds/{round_id}/stop", operation_id="stop_round", status_code=202)
def stop_round(round_id: int, stopped: StoppedRound) -> RoundStarted:
    """Clear the saved progress of a round stopped while it waited for a handler. Work
    in hand sees the stop in the backend before its next claim or model call, and
    clears its own."""
    if running.what != working(round_id):
        graph.checkpointer().delete_thread(stopped.thread_id)
    return RoundStarted(round_id=round_id)


@app.post("/claims/{claim_id}/resume", operation_id="resume_claim", status_code=202)
def resume_claim(claim_id: str, background: BackgroundTasks) -> dict[str, str]:
    """Pick a claim back up after a handler's sign-off, without waiting for it."""
    background.add_task(resume, claim_id)
    return {"claim_id": claim_id}
