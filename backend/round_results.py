"""What the improver reads at the start of a round, as in our team's lab
(labs/week2day5.ipynb): the current version, its scores, its mistakes and weakest
explanations on the evaluation set, and the rules it works to. From the held-out set it
holds the scores and nothing else."""

import json
from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel
from sqlalchemy import Connection, func, select

from backend import db, spending
from backend.configurations import Configuration, current_version
from backend.db import Conn
from backend.evaluations import EvaluationClaim, evaluation_claims, version_scores
from backend.rounds import CLOSED, all_rounds, find_open
from backend.scoring import VersionScores
from backend.settings import (
    Margins,
    ModelAllowed,
    Objectives,
    Settings,
    models_allowed,
)
from backend.verdict import RULE

WEAKEST = 5

router = APIRouter()


class Explained(BaseModel):
    decision: str | None
    payout: float | None
    reason: str | None


class ByAgent(Explained):
    section: str | None


class ByHandler(Explained):
    reference: str


class ByJudge(BaseModel):
    grade: float | None
    letter: str | None
    same_grounds: float | None
    same_section: float | None


class ClaimResult(BaseModel):
    """One evaluation claim: the agent's answer beside the handler's, with the judge's
    grade and its two checks as how likely each is to be true."""

    claim_id: str
    summary: str
    agent: ByAgent
    handler: ByHandler
    judge: ByJudge


class EvaluationSetResults(BaseModel):
    wrong: list[ClaimResult]
    explained_least_well: list[ClaimResult]


class EarlierRound(BaseModel):
    round: int
    recipe_version: int
    version: int | None
    model: str | None
    reasoning_effort: str | None
    reason: str | None
    kept: bool | None
    why: str | None
    note: str | None
    rejections: list[str]
    held_out_before: VersionScores | None
    held_out_after: VersionScores | None


class RoundResults(BaseModel):
    current_version: Configuration
    scores: dict[str, VersionScores]
    evaluation_set: EvaluationSetResults
    earlier_rounds: list[EarlierRound]
    objectives_on_the_held_out_set: Objectives
    noise: Margins
    tolerance: Margins
    rule: str
    spending_limit: float
    spending_left: float
    models_allowed: list[ModelAllowed]


def beside_handlers(
    conn: Connection, claims: list[EvaluationClaim]
) -> list[ClaimResult]:
    """Put each claim's answer beside the handler's, with both reasons."""
    query = (
        select(
            db.claims.c.claim_id,
            db.claims.c.record,
            db.claims.c.policy_section,
            db.handler_decisions.c.reason,
            db.handler_decisions.c.reference,
        )
        .join(
            db.handler_decisions,
            db.handler_decisions.c.claim_id == db.claims.c.source_claim_id,
        )
        .where(db.claims.c.claim_id.in_([c.claim_id for c in claims]))
    )
    reasons = {row.claim_id: row for row in conn.execute(query)}
    return [
        ClaimResult(
            claim_id=c.source_claim_id,
            summary=json.loads(reasons[c.claim_id].record)["summary"],
            agent=ByAgent(
                decision=c.decision,
                payout=c.payout,
                reason=c.reason,
                section=reasons[c.claim_id].policy_section,
            ),
            handler=ByHandler(
                decision=c.handler_decision,
                payout=c.handler_payout,
                reason=reasons[c.claim_id].reason,
                reference=reasons[c.claim_id].reference,
            ),
            judge=ByJudge(**c.model_dump(include=set(ByJudge.model_fields))),
        )
        for c in claims
    ]


def latest_results(conn: Connection, version: int) -> EvaluationSetResults:
    """Return the claims a version got wrong in its latest evaluation on the
    evaluation set, and the right ones it explained least well."""
    run_id = conn.execute(
        select(func.max(db.runs.c.run_id))
        .where(db.runs.c.config_version == version)
        .where(db.runs.c.eval_set == "evaluation")
        .where(db.runs.c.round_id.is_not(None))
        .where(db.runs.c.status == "finished")
    ).scalar_one()
    claims = evaluation_claims(conn, [run_id])[run_id]
    graded = [c for c in claims if c.right and c.grade is not None]
    weakest = sorted(graded, key=lambda c: c.grade or 0.0)[:WEAKEST]
    return EvaluationSetResults(
        wrong=beside_handlers(conn, [c for c in claims if not c.right]),
        explained_least_well=beside_handlers(conn, weakest),
    )


def earlier_rounds(conn: Connection) -> list[EarlierRound]:
    """Return the rounds before this one, oldest first, with what each tried."""
    closed = [r for r in all_rounds(conn) if r.stage in CLOSED]
    return [
        EarlierRound(
            round=r.round_id,
            reason=r.version_reason,
            rejections=[d.reason for d in r.decisions if not d.approved],
            **r.model_dump(
                include=set(EarlierRound.model_fields) - {"round", "reason"}
            ),
        )
        for r in reversed(closed)
    ]


@router.get("/api/runs/rounds/{round_id}/results", operation_id="read_round_results")
def read_round_results(round_id: int, conn: Conn) -> RoundResults:
    """Read the results an open round's improver works from."""
    row = find_open(conn, round_id)
    settings = Settings.model_validate_json(row["settings"])
    version = current_version(conn)
    scores = version_scores(conn)
    limit = settings.spending_limit
    configuration: dict[str, Any] = version.model_dump(
        include=set(Configuration.model_fields)
    )
    return RoundResults(
        current_version=Configuration(**configuration),
        scores={
            eval_set: scores[(version.version, eval_set)]
            for eval_set in ("evaluation", "held_out")
        },
        evaluation_set=latest_results(conn, version.version),
        earlier_rounds=earlier_rounds(conn),
        objectives_on_the_held_out_set=settings.objectives,
        noise=settings.noise,
        tolerance=settings.tolerance,
        rule=RULE,
        spending_limit=limit,
        spending_left=max(limit - spending.spent(conn, round_id), 0.0),
        models_allowed=models_allowed(),
    )
