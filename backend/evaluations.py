"""The evaluations on the Scoreboard: each claim's answer beside the handler's, and the
measures, with the averages that make up each version's scores."""

from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from sqlalchemy import Connection, func, select

from backend import db, scoring
from backend.configurations import VERSION_QUERY, Version, as_version
from backend.db import Reader
from backend.runs import Run, find_run, judge_cost, model_cost, run_seconds
from backend.scoring import Measures, VersionScores, average_scores

router = APIRouter()


class EvaluationClaim(BaseModel):
    claim_id: str
    source_claim_id: str
    customer_name: str
    status: str
    decision: str | None
    payout: float | None
    reason: str | None
    handler_decision: str
    handler_payout: float
    right: bool
    mistake_cost: float
    letter: str | None
    grade: float | None
    same_grounds: float | None
    same_section: float | None
    model_cost: float
    seconds: float


class EvaluationSummary(BaseModel):
    run: Run
    measures: Measures


class EvaluationDetail(EvaluationSummary):
    claims: list[EvaluationClaim]
    model_cost: float
    judge_cost: float


def totals_by_claim(
    conn: Connection, column: Any, run_ids: list[int]
) -> dict[str, float]:
    """Sum a column of the cost or time records for each claim in some runs."""
    table = column.table
    query = (
        select(table.c.claim_id, func.sum(column))
        .where(table.c.run_id.in_(run_ids))
        .group_by(table.c.claim_id)
    )
    return {claim_id: total for claim_id, total in conn.execute(query).all()}


def evaluation_claims(
    conn: Connection, run_ids: list[int]
) -> dict[int, list[EvaluationClaim]]:
    """Return each evaluation's claims in order, with the agent's answer beside the
    handler's, the scores, the judge's grade, and the model cost and time of each."""
    costs = totals_by_claim(conn, db.model_calls.c.cost, run_ids)
    seconds = totals_by_claim(conn, db.claim_work.c.seconds, run_ids)
    query = (
        select(
            db.run_claims.c.run_id,
            db.claims.c.claim_id,
            db.claims.c.source_claim_id,
            db.customers.c.name.label("customer_name"),
            db.claims.c.status,
            db.claims.c.decision,
            db.claims.c.payout,
            db.claims.c.reason,
            db.handler_decisions.c.decision.label("handler_decision"),
            db.handler_decisions.c.payout.label("handler_payout"),
            db.grades.c.letter,
            db.grades.c.grade,
            db.grades.c.same_grounds,
            db.grades.c.same_section,
        )
        .select_from(
            db.run_claims.join(db.claims)
            .join(db.customers)
            .join(
                db.handler_decisions,
                db.handler_decisions.c.claim_id == db.claims.c.source_claim_id,
            )
            .outerjoin(db.grades, db.grades.c.claim_id == db.claims.c.claim_id)
        )
        .where(db.run_claims.c.run_id.in_(run_ids))
        .order_by(db.run_claims.c.run_id, db.run_claims.c.position)
    )
    claims: dict[int, list[EvaluationClaim]] = {run_id: [] for run_id in run_ids}
    for row in conn.execute(query).mappings():
        agent = scoring.agent_answer(row["decision"], row["payout"])
        handler = scoring.Answer(row["handler_decision"], row["handler_payout"])
        claims[row["run_id"]].append(
            EvaluationClaim(
                **{k: v for k, v in row.items() if k != "run_id"},
                right=scoring.is_right(agent, handler),
                mistake_cost=scoring.mistake_cost(agent, handler),
                model_cost=costs.get(row["claim_id"], 0.0),
                seconds=seconds.get(row["claim_id"], 0.0),
            )
        )
    return claims


def evaluation_measures(run: Run, claims: list[EvaluationClaim]) -> Measures:
    """Score an evaluation from its claims."""
    return scoring.measures(
        [
            scoring.Scored(
                agent=scoring.agent_answer(c.decision, c.payout),
                handler=scoring.Answer(c.handler_decision, c.handler_payout),
                model_cost=c.model_cost,
                seconds=c.seconds,
                grade=c.grade,
            )
            for c in claims
        ],
        run_seconds(run),
    )


def version_scores(conn: Connection) -> dict[tuple[int, str], VersionScores]:
    """Return each version's scores on each labelled set: the averages of the
    finished, whole-set evaluations that rounds ran on it."""
    rows = (
        conn.execute(
            select(db.runs)
            .where(db.runs.c.kind == "evaluation")
            .where(db.runs.c.status == "finished")
            .where(db.runs.c.round_id.is_not(None))
            .where(~db.runs.c.tiny)
        )
        .mappings()
        .all()
    )
    claims = evaluation_claims(conn, [r["run_id"] for r in rows])
    measured: dict[tuple[int, str], list[Measures]] = {}
    for row in rows:
        run = Run(**row, claim_ids=[])
        scores = evaluation_measures(run, claims[run.run_id])
        measured.setdefault((row["config_version"], row["eval_set"]), []).append(scores)
    averages = {key: average_scores(runs) for key, runs in measured.items()}
    return {key: scores for key, scores in averages.items() if scores}


class VersionSummary(Version):
    """A version with its scores on the held-out set, once a round has run it there."""

    held_out: VersionScores | None


@router.get("/api/configurations", operation_id="list_versions")
def list_versions(conn: Reader) -> list[VersionSummary]:
    """List the versions of the claim agent's configuration, newest first, with each
    one's held-out scores."""
    scores = version_scores(conn)
    rows = conn.execute(VERSION_QUERY.order_by(db.configurations.c.version.desc()))
    versions = [as_version(row) for row in rows.mappings()]
    return [
        VersionSummary(**v.model_dump(), held_out=scores.get((v.version, "held_out")))
        for v in versions
    ]


@router.get("/api/evaluations", operation_id="list_evaluations")
def list_evaluations(conn: Reader) -> list[EvaluationSummary]:
    """List the evaluations, newest first, each with its measures."""
    rows = (
        conn.execute(
            select(db.runs)
            .where(db.runs.c.kind == "evaluation")
            .order_by(db.runs.c.run_id.desc())
        )
        .mappings()
        .all()
    )
    claims = evaluation_claims(conn, [r["run_id"] for r in rows])
    summaries = []
    for row in rows:
        run_claims_ = claims[row["run_id"]]
        run = Run(**row, claim_ids=[c.claim_id for c in run_claims_])
        summaries.append(
            EvaluationSummary(run=run, measures=evaluation_measures(run, run_claims_))
        )
    return summaries


@router.get("/api/evaluations/{run_id}", operation_id="get_evaluation")
def get_evaluation(run_id: int, conn: Reader) -> EvaluationDetail:
    """Get one evaluation: its claims beside the handlers' decisions, and its scores."""
    run = find_run(conn, run_id)
    if run.kind != "evaluation":
        raise HTTPException(404, f"No evaluation {run_id}")
    claims = evaluation_claims(conn, [run_id])[run_id]
    return EvaluationDetail(
        run=run,
        claims=claims,
        measures=evaluation_measures(run, claims),
        model_cost=model_cost(conn, run_id),
        judge_cost=judge_cost(conn, run_id),
    )
