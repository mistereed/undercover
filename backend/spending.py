"""What a round has spent of its limit, and what an evaluation is likely to cost it:
the improver's calls, and its evaluations' claim agents and judge."""

from pydantic import BaseModel, computed_field
from sqlalchemy import Connection, Table, func, select

from backend import db
from backend.settings import ModelAllowed, models_allowed


class RoundCost(BaseModel):
    """What a round cost, by who spent it."""

    improver: float = 0.0
    claim_agents: float = 0.0
    judge: float = 0.0

    @computed_field
    @property
    def total(self) -> float:
        return self.improver + self.claim_agents + self.judge


def costs_by_round(conn: Connection) -> dict[int, RoundCost]:
    """Return what each round has cost so far."""
    totals: dict[int, RoundCost] = {}
    improver = select(
        db.improver_calls.c.round_id, func.sum(db.improver_calls.c.cost)
    ).group_by(db.improver_calls.c.round_id)
    for round_id, cost in conn.execute(improver).all():
        totals.setdefault(round_id, RoundCost()).improver = cost
    for field, table in (("claim_agents", db.model_calls), ("judge", db.grades)):
        query = (
            select(db.runs.c.round_id, func.sum(table.c.cost))
            .select_from(table.join(db.runs, db.runs.c.run_id == table.c.run_id))
            .where(db.runs.c.round_id.is_not(None))
            .group_by(db.runs.c.round_id)
        )
        for round_id, cost in conn.execute(query).all():
            setattr(totals.setdefault(round_id, RoundCost()), field, cost)
    return totals


def spent(conn: Connection, round_id: int) -> float:
    """Return what one round has spent so far, in one query, as it's asked before
    every claim of the round's evaluations."""

    def in_runs(table: Table):
        return (
            select(func.coalesce(func.sum(table.c.cost), 0.0))
            .select_from(table.join(db.runs, db.runs.c.run_id == table.c.run_id))
            .where(db.runs.c.round_id == round_id)
            .scalar_subquery()
        )

    improver = (
        select(func.coalesce(func.sum(db.improver_calls.c.cost), 0.0))
        .where(db.improver_calls.c.round_id == round_id)
        .scalar_subquery()
    )
    return conn.execute(
        select(improver + in_runs(db.model_calls) + in_runs(db.grades))
    ).scalar_one()


def cost_per_claim(conn: Connection, table: Table) -> list[tuple[str, float]]:
    """Return each finished evaluation's model with its average cost per claim, from
    the claim agents' calls or the judge's."""
    claims = (
        select(db.run_claims.c.run_id, func.count().label("claims"))
        .group_by(db.run_claims.c.run_id)
        .subquery()
    )
    query = (
        select(db.runs.c.model, func.sum(table.c.cost) / claims.c.claims)
        .select_from(
            table.join(db.runs, db.runs.c.run_id == table.c.run_id).join(
                claims, claims.c.run_id == db.runs.c.run_id
            )
        )
        .where(db.runs.c.kind == "evaluation")
        .where(db.runs.c.status == "finished")
        .group_by(db.runs.c.run_id, db.runs.c.model, claims.c.claims)
    )
    return [(model, cost) for model, cost in conn.execute(query).all()]


def price_ratio(model: str, current: str) -> float:
    """How much more a model costs than the current one: the larger of the ratios of
    their input and output prices."""
    prices: dict[str, ModelAllowed] = {m.model: m for m in models_allowed()}
    new, old = prices[model], prices[current]
    return max(new.input_price / old.input_price, new.output_price / old.output_price)


def estimate(conn: Connection, model: str, current: str, claims: int) -> float:
    """Return what evaluating a model on some claims is likely to cost: the highest
    cost per claim seen so far for it, or for the current model scaled by their
    prices, with the judge's."""
    seen = cost_per_claim(conn, db.model_calls)
    judge = max((cost for _, cost in cost_per_claim(conn, db.grades)), default=0.0)

    def highest(name: str) -> float:
        return max((cost for m, cost in seen if m == name), default=0.0)

    agent = highest(model)
    if not agent and model != current:
        agent = highest(current) * price_ratio(model, current)
    return claims * (agent + judge)
