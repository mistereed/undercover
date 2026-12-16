"""The runs of claim agents: each dispatch of the queue and each evaluation of a
labelled set's copies, from start to finish."""

import json
from datetime import datetime
from typing import Any, Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import Connection, func, insert, select, update

from backend import agent_service, db, judge
from backend.auth import SignedIn
from backend.claims import find_claim
from backend.configurations import Version, current_version, find_version
from backend.db import Conn, Reader
from backend.settings import MOST_AT_ONCE

EvalSet = Literal["evaluation", "held_out"]

router = APIRouter()


class NewDispatch(BaseModel):
    n: int = Field(ge=1, le=MOST_AT_ONCE)
    claim_ids: list[str]


class NewDispatchStart(BaseModel):
    n: int = Field(ge=1, le=MOST_AT_ONCE)


class Started(BaseModel):
    n: int


class NewEvaluation(BaseModel):
    """An evaluation as it starts, with the improver's round it's part of, if any."""

    n: int = Field(ge=1, le=MOST_AT_ONCE)
    eval_set: EvalSet
    tiny: bool
    round_id: int | None


class NewEvaluationStart(BaseModel):
    eval_set: EvalSet
    tiny: bool
    n: int = Field(ge=1, le=MOST_AT_ONCE)


class StartedEvaluation(BaseModel):
    eval_set: EvalSet
    tiny: bool
    n: int


class StopBefore(BaseModel):
    started_before: str = Field(min_length=1)


class Run(BaseModel):
    run_id: int
    kind: str
    n: int
    model: str
    reasoning_effort: str
    config_version: int
    round_id: int | None
    eval_set: str | None
    tiny: bool | None
    status: str
    started_at: str
    finished_at: str | None
    claim_ids: list[str]


class RunClaim(BaseModel):
    claim_id: str
    customer_name: str
    status: str
    decision: str | None
    payout: float | None


class HeldPayout(BaseModel):
    claim_id: str
    payout: float


class RunSummary(BaseModel):
    approved: int
    declined: int
    referred: int
    awaiting_sign_off: list[HeldPayout]
    left_for_handler: list[str]
    unfinished: list[str]


class DispatchDetail(BaseModel):
    run: Run
    claims: list[RunClaim]
    summary: RunSummary
    model_cost: float
    seconds: float


def find_run(conn: Connection, run_id: int) -> Run:
    """Return a run with the ids of its claims, or raise 404."""
    row = (
        conn.execute(select(db.runs).where(db.runs.c.run_id == run_id))
        .mappings()
        .first()
    )
    if row is None:
        raise HTTPException(404, f"No run {run_id}")
    claim_ids = conn.execute(
        select(db.run_claims.c.claim_id)
        .where(db.run_claims.c.run_id == run_id)
        .order_by(db.run_claims.c.position)
    ).scalars()
    return Run(**row, claim_ids=list(claim_ids))


def find_running(conn: Connection, run_id: int) -> Run:
    """Return a run that is running, or raise 404 or 409."""
    run = find_run(conn, run_id)
    if run.status != "running":
        raise HTTPException(409, f"Run {run_id} isn't running")
    return run


def open_run(conn: Connection, version: Version, **values: Any) -> int:
    """Record a new run as running, on a version of the claim agent's configuration,
    and return its id."""
    return conn.execute(
        insert(db.runs)
        .values(
            status="running",
            started_at=db.now(),
            config_version=version.version,
            model=version.model,
            reasoning_effort=version.reasoning_effort,
            **values,
        )
        .returning(db.runs.c.run_id)
    ).scalar_one()


def add_run_claims(conn: Connection, run_id: int, claim_ids: list[str]) -> None:
    """Record the claims a run works, in the order it listed them."""
    if claim_ids:
        conn.execute(
            insert(db.run_claims),
            [
                {"run_id": run_id, "claim_id": claim_id, "position": position}
                for position, claim_id in enumerate(claim_ids)
            ],
        )


@router.post("/api/runs/dispatches", operation_id="open_dispatch")
def open_dispatch(new: NewDispatch, conn: Conn) -> Run:
    """Record a dispatch as it starts, on the current version, with its claims."""
    for claim_id in new.claim_ids:
        find_claim(conn, claim_id)
    run_id = open_run(conn, current_version(conn), kind="dispatch", n=new.n)
    add_run_claims(conn, run_id, new.claim_ids)
    return find_run(conn, run_id)


def make_copies(conn: Connection, run_id: int, eval_set: str, tiny: bool) -> list[str]:
    """Copy a labelled set's claims, or its tiny five, into the claims table for one
    evaluation, waiting, each with a new id written into its record too."""
    query = (
        select(db.labelled_claims)
        .where(db.labelled_claims.c.eval_set == eval_set)
        .order_by(db.labelled_claims.c.position)
    )
    if tiny:
        query = query.where(db.labelled_claims.c.tiny)
    copies = []
    for row in conn.execute(query).mappings():
        record = json.loads(row["record"])
        record["claim_id"] = f"{row['claim_id']}-E{run_id}"
        copies.append(
            {
                "claim_id": record["claim_id"],
                "position": row["position"],
                "policy_id": record["policy_id"],
                "customer_id": record["customer_id"],
                "claim_type": record["claim_type"],
                "submitted_on": record["submitted_on"],
                "amount_claimed": record["amount_claimed"],
                "record": json.dumps(record),
                "status": "waiting",
                "attempts": 0,
                "source_claim_id": row["claim_id"],
                "evaluation_id": run_id,
            }
        )
    conn.execute(insert(db.claims), copies)
    return [c["claim_id"] for c in copies]


def round_version(conn: Connection, round_id: int) -> Version:
    """Return the version an open round evaluates: the one under test, or the current
    one before it has any. Raise 409 once the round has finished or stopped."""
    row = conn.execute(
        select(db.rounds).where(db.rounds.c.round_id == round_id)
    ).one_or_none()
    if row is None or row.finished_at is not None:
        raise HTTPException(409, f"Round {round_id} isn't open.")
    return find_version(conn, row.version or row.base_version)


@router.post("/api/runs/evaluations", operation_id="open_evaluation")
def open_evaluation(new: NewEvaluation, conn: Conn) -> Run:
    """Record an evaluation as it starts and make the copies of the claims it works."""
    version = (
        current_version(conn)
        if new.round_id is None
        else round_version(conn, new.round_id)
    )
    run_id = open_run(conn, version, kind="evaluation", **new.model_dump())
    add_run_claims(conn, run_id, make_copies(conn, run_id, new.eval_set, new.tiny))
    return find_run(conn, run_id)


def explanations(conn: Connection, run_id: int) -> dict[str, judge.Explanation]:
    """Return each of an evaluation's claims with the handler's reason beside the
    agent's, for the judge."""
    query = (
        select(
            db.claims.c.claim_id,
            db.claims.c.decision,
            db.claims.c.reason,
            db.claims.c.policy_section,
            db.handler_decisions.c.decision.label("handler_decision"),
            db.handler_decisions.c.reason.label("handler_reason"),
            db.handler_decisions.c.reference,
        )
        .select_from(
            db.run_claims.join(db.claims).join(
                db.handler_decisions,
                db.handler_decisions.c.claim_id == db.claims.c.source_claim_id,
            )
        )
        .where(db.run_claims.c.run_id == run_id)
    )
    return {
        row.claim_id: judge.Explanation(
            handler=judge.HandlerReason(
                decision=row.handler_decision,
                reason=row.handler_reason,
                reference=row.reference,
            ),
            agent=judge.AgentReason(
                decision=row.decision, reason=row.reason, section=row.policy_section
            )
            if row.decision
            else None,
        )
        for row in conn.execute(query)
    }


def judge_cost(conn: Connection, run_id: int) -> float:
    """Return what the judge's calls for a run cost."""
    total = conn.execute(
        select(func.sum(db.grades.c.cost)).where(db.grades.c.run_id == run_id)
    ).scalar()
    return total or 0.0


def was_cut_short(conn: Connection, run: Run) -> bool:
    """Say whether a round's evaluation ended early: its round stopped, or spent its
    limit with claims left that no claim agent started."""
    if run.round_id is None:
        return False
    stopped = conn.execute(
        select(db.rounds.c.finished_at).where(db.rounds.c.round_id == run.round_id)
    ).scalar_one()
    claims = run_claims(conn, run.run_id)
    return stopped is not None or any(c.status == "waiting" for c in claims)


@router.post("/api/runs/{run_id}/finish", operation_id="finish_run")
def finish_run(run_id: int) -> Run:
    """Mark a dispatch or evaluation finished once its claims are worked and an
    evaluation's are graded, or stopped if its round cut it short."""
    with db.engine().begin() as conn:
        run = find_running(conn, run_id)
        worked_at = db.now()
        cut_short = was_cut_short(conn, run)
        graded = run.kind == "evaluation" and not cut_short
        to_grade = explanations(conn, run_id) if graded else {}
    # No connection is held while the judge grades.
    grades = judge.grade_all(to_grade)
    with db.engine().begin() as conn:
        find_running(conn, run_id)
        if grades:
            conn.execute(
                insert(db.grades),
                [
                    {"claim_id": claim_id, "run_id": run_id, **grade.model_dump()}
                    for claim_id, grade in grades.items()
                ],
            )
        conn.execute(
            update(db.runs)
            .where(db.runs.c.run_id == run_id)
            .values(
                status="stopped" if cut_short else "finished", finished_at=worked_at
            )
        )
        return find_run(conn, run_id)


def run_claims(conn: Connection, run_id: int) -> list[RunClaim]:
    """Return a run's claims, in the order it listed them, with where each stands."""
    query = (
        select(
            db.claims.c.claim_id,
            db.customers.c.name.label("customer_name"),
            db.claims.c.status,
            db.claims.c.decision,
            db.claims.c.payout,
        )
        .select_from(db.run_claims.join(db.claims).join(db.customers))
        .where(db.run_claims.c.run_id == run_id)
        .order_by(db.run_claims.c.position)
    )
    return [RunClaim(**r) for r in conn.execute(query).mappings()]


def summarize(claims: list[RunClaim]) -> RunSummary:
    """Sum up a run from our records: its decisions, the payouts waiting for a
    sign-off, and the claims left for a handler or not yet finished."""
    return RunSummary(
        approved=sum(c.decision == "approve" for c in claims),
        declined=sum(c.decision == "decline" for c in claims),
        referred=sum(c.decision == "refer" for c in claims),
        awaiting_sign_off=[
            HeldPayout(claim_id=c.claim_id, payout=c.payout or 0.0)
            for c in claims
            if c.status == "awaiting_sign_off"
        ],
        left_for_handler=[c.claim_id for c in claims if c.status == "needs_handler"],
        unfinished=[
            c.claim_id for c in claims if c.status in ("waiting", "in_progress")
        ],
    )


def model_cost(conn: Connection, run_id: int) -> float:
    """Return what a run's model calls cost, failed attempts included."""
    total = conn.execute(
        select(func.sum(db.model_calls.c.cost)).where(db.model_calls.c.run_id == run_id)
    ).scalar()
    return total or 0.0


def run_seconds(run: Run) -> float:
    """Return how long a run took, or has taken so far."""
    finished = datetime.fromisoformat(run.finished_at or db.now())
    return (finished - datetime.fromisoformat(run.started_at)).total_seconds()


@router.post("/api/runs/stop", operation_id="stop_running_runs")
def stop_running_runs(before: StopBefore, conn: Conn) -> list[int]:
    """Mark every run still running that started before a time as stopped."""
    stopped = conn.execute(
        update(db.runs)
        .where(db.runs.c.status == "running")
        .where(db.runs.c.started_at < before.started_before)
        .values(status="stopped", finished_at=db.now())
        .returning(db.runs.c.run_id)
    ).scalars()
    return sorted(stopped)


@router.post("/api/dispatches", operation_id="start_dispatch", status_code=202)
def start_dispatch(start: NewDispatchStart, _: SignedIn) -> Started:
    """Start a dispatch of up to N claim agents at once through the agent's service."""
    return Started(**agent_service.start_dispatch(start.n))


@router.post("/api/evaluations", operation_id="start_evaluation", status_code=202)
def start_evaluation(start: NewEvaluationStart, _: SignedIn) -> StartedEvaluation:
    """Start an evaluation of a labelled set, or its tiny five, through the service."""
    return StartedEvaluation(
        **agent_service.start_evaluation(start.eval_set, start.tiny, start.n)
    )


@router.get("/api/dispatches/latest", operation_id="get_latest_dispatch")
def get_latest_dispatch(conn: Reader) -> DispatchDetail | None:
    """Get the newest dispatch with its claims, summary, model cost and time."""
    run_id = conn.execute(
        select(func.max(db.runs.c.run_id)).where(db.runs.c.kind == "dispatch")
    ).scalar()
    if run_id is None:
        return None
    run = find_run(conn, run_id)
    claims = run_claims(conn, run_id)
    return DispatchDetail(
        run=run,
        claims=claims,
        summary=summarize(claims),
        model_cost=model_cost(conn, run_id),
        seconds=run_seconds(run),
    )
