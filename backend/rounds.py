"""The improver's rounds: what each one proposed, tried and cost, and where it stands.

The agent's service records a round as it happens, under /api/runs/rounds. A handler
starts and stops a round and decides its proposals under /api/rounds. Nothing the
improver proposes takes effect until a handler approves it, and the backend alone keeps
or rolls back a version. A round that has finished or stopped refuses every write.
"""

from typing import Annotated, Any, Literal

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from pydantic import BaseModel, Field, TypeAdapter
from sqlalchemy import Connection, RowMapping, func, insert, select, update

from backend import agent_service, db, spending
from backend.auth import Handler, senior_to
from backend.configurations import current_version, find_version
from backend.db import Conn, Reader
from backend.diffs import DiffLine, diff
from backend.evaluations import version_scores
from backend.runs import EvalSet, StopBefore
from backend.scoring import VersionScores
from backend.settings import Settings, current_settings, models_allowed
from backend.verdict import Verdict, verdict

Stage = Literal[
    "first_evaluations",
    "improver_working",
    "change_waiting",
    "evaluations",
    "verdict",
    "recipe_waiting",
    "finished",
    "stopped",
]
WAITING = {"change": "change_waiting", "recipe": "recipe_waiting"}
CLOSED = ("finished", "stopped")
RUNS_NEEDED: dict[EvalSet, int] = {"evaluation": 1, "held_out": 2}
EVALUATIONS = sum(RUNS_NEEDED.values())
CUT_SHORT = "Its evaluations were stopped before they finished"
RESTARTED = "The agent's service restarted while the improver was working"

router = APIRouter()


class NewRound(BaseModel):
    thread_id: str = Field(min_length=1)
    handler_id: str


class RoundWork(BaseModel):
    """What the agent's service needs to work a round."""

    round_id: int
    thread_id: str
    recipe: str
    agents_at_once: int
    first_evaluations: list[EvalSet]


class StageReached(BaseModel):
    stage: Literal["first_evaluations", "improver_working", "evaluations"]
    progress: int | None


class ChangeProposal(BaseModel):
    """A new version of the claim agent's configuration, as the improver wants it."""

    kind: Literal["change"]
    instructions: str = Field(min_length=1)
    model: str
    reasoning_effort: str
    reason: str = Field(min_length=1)


class RecipeProposal(BaseModel):
    """A new version of the improver's recipe, as the improver wants it."""

    kind: Literal["recipe"]
    recipe: str = Field(min_length=1)
    reason: str = Field(min_length=1)


Proposal = Annotated[ChangeProposal | RecipeProposal, Field(discriminator="kind")]
PROPOSAL: TypeAdapter[ChangeProposal | RecipeProposal] = TypeAdapter(Proposal)


class Answer(BaseModel):
    """A handler's answer to a proposal; a rejection needs a reason."""

    approved: bool
    reason: str


class AnswerBy(Answer):
    handler_id: str


class RoundSpending(BaseModel):
    """Whether a round is still open, and what's left of its limit."""

    open: bool
    spent: float
    left: float


class EvaluationCheck(BaseModel):
    affordable: bool
    why: str


class RoundVerdict(Verdict):
    """The verdict on a round's version, with the scores behind it."""

    version: int
    current_version: int
    held_out_before: VersionScores | None
    held_out_after: VersionScores | None
    evaluation_set_after: VersionScores | None


class ImproverCall(BaseModel):
    input_tokens: int = Field(ge=0)
    output_tokens: int = Field(ge=0)
    cost: float = Field(ge=0)


class RoundEnd(BaseModel):
    stopped: bool
    note: str | None


class RoundStarted(BaseModel):
    round_id: int


class RoundDecision(BaseModel):
    """A handler's answer to one of a round's proposals."""

    kind: Literal["change", "recipe"]
    proposal_reason: str
    approved: bool
    reason: str
    handler: str
    at: str


class Round(BaseModel):
    round_id: int
    recipe_version: int
    base_version: int
    settings: Settings
    stage: Stage
    progress: int | None
    version: int | None
    model: str | None
    reasoning_effort: str | None
    version_reason: str | None
    held_out_before: VersionScores | None
    held_out_after: VersionScores | None
    kept: bool | None
    why: str | None
    note: str | None
    started_by: str
    started_at: str
    finished_at: str | None
    cost: spending.RoundCost
    decisions: list[RoundDecision]


class ProposalView(BaseModel):
    """The proposal waiting for a handler, as what it would change."""

    kind: Literal["change", "recipe"]
    reason: str
    base_version: int
    model: str | None
    reasoning_effort: str | None
    model_before: str | None
    reasoning_effort_before: str | None
    changes: list[DiffLine]


class RoundDetail(Round):
    proposal: ProposalView | None


def find_open(conn: Connection, round_id: int) -> RowMapping:
    """Return a round's row, locked until the change is saved, or raise 404, or 409
    once it has finished or stopped."""
    query = select(db.rounds).where(db.rounds.c.round_id == round_id)
    row = conn.execute(query.with_for_update()).mappings().first()
    if row is None:
        raise HTTPException(404, f"No round {round_id}")
    if row["stage"] in CLOSED:
        raise HTTPException(409, f"Round {round_id} has {row['stage']}.")
    return row


def update_round(conn: Connection, round_id: int, **values: Any) -> None:
    """Change a round's record, noting when it reached a stage."""
    if "stage" in values:
        values = {"progress": None, **values, "stage_at": db.now()}
    conn.execute(
        update(db.rounds).where(db.rounds.c.round_id == round_id).values(**values)
    )


def set_state(conn: Connection, version: int, state: str) -> None:
    """Change where a version of the configuration stands."""
    conn.execute(
        update(db.configurations)
        .where(db.configurations.c.version == version)
        .values(state=state)
    )


def version_under_test(conn: Connection, row: RowMapping) -> int | None:
    """Return the version a round is trying, if it has no verdict yet."""
    return None if row["kept"] is not None else row["version"]


def close(conn: Connection, row: RowMapping, stage: Stage, note: str | None) -> None:
    """Finish or stop a round. A version still without a verdict is rolled back, and
    the current version stays; a verdict already given stands."""
    version = version_under_test(conn, row)
    if version is not None:
        set_state(conn, version, "rolled_back")
    update_round(
        conn,
        row["round_id"],
        stage=stage,
        note=note,
        proposal=None,
        finished_at=db.now(),
    )


def latest_recipe(conn: Connection) -> RowMapping:
    """Return the newest recipe, which the next round follows."""
    query = select(db.recipes).order_by(db.recipes.c.version.desc()).limit(1)
    return conn.execute(query).mappings().one()


def evaluations_needed(conn: Connection, version: int) -> list[EvalSet]:
    """Return the evaluations a version still lacks: one on the evaluation set and
    two on the held-out set."""
    scores = version_scores(conn)

    def had(eval_set: EvalSet) -> int:
        found = scores.get((version, eval_set))
        return found.runs if found else 0

    return [
        eval_set
        for eval_set, runs in RUNS_NEEDED.items()
        for _ in range(runs - had(eval_set))
    ]


@router.post("/api/runs/rounds", operation_id="open_round")
def open_round(new: NewRound, conn: Conn) -> RoundWork:
    """Record a round as it starts, on the newest recipe and the settings in force."""
    still_open = conn.execute(
        select(db.rounds.c.round_id).where(db.rounds.c.stage.not_in(CLOSED))
    ).scalar()
    if still_open is not None:
        raise HTTPException(409, f"Round {still_open} is still open.")
    now = db.now()
    round_id = conn.execute(
        insert(db.rounds)
        .values(
            thread_id=new.thread_id,
            recipe_version=latest_recipe(conn)["version"],
            base_version=current_version(conn).version,
            settings=current_settings(conn).model_dump_json(),
            stage="improver_working",
            stage_at=now,
            started_by=new.handler_id,
            started_at=now,
        )
        .returning(db.rounds.c.round_id)
    ).scalar_one()
    return round_work(conn, round_id)


def round_work(conn: Connection, round_id: int) -> RoundWork:
    """Gather what the agent's service needs to work a round."""
    row = find_open(conn, round_id)
    recipe = conn.execute(
        select(db.recipes.c.recipe).where(db.recipes.c.version == row["recipe_version"])
    ).scalar_one()
    settings = Settings.model_validate_json(row["settings"])
    return RoundWork(
        round_id=round_id,
        thread_id=row["thread_id"],
        recipe=recipe,
        agents_at_once=settings.agents_at_once,
        first_evaluations=evaluations_needed(conn, row["base_version"]),
    )


@router.get("/api/runs/rounds/{round_id}", operation_id="get_round_work")
def get_round_work(round_id: int, conn: Conn) -> RoundWork:
    """Get what the agent's service needs to carry an open round on."""
    return round_work(conn, round_id)


@router.post("/api/runs/rounds/{round_id}/stage", operation_id="record_round_stage")
def record_round_stage(round_id: int, reached: StageReached, conn: Conn) -> Stage:
    """Record where a round has got to, with its evaluation's number of three."""
    find_open(conn, round_id)
    update_round(conn, round_id, **reached.model_dump())
    return reached.stage


def refuse_proposal(
    conn: Connection, row: RowMapping, proposal: ChangeProposal | RecipeProposal
) -> str | None:
    """Say why a proposal can't go to a handler, if it can't: a round makes one
    change and one new recipe, and a change keeps to the models allowed."""
    made = [
        PROPOSAL.validate_json(p).kind
        for p in conn.execute(
            select(db.round_decisions.c.proposal)
            .where(db.round_decisions.c.round_id == row["round_id"])
            .where(db.round_decisions.c.approved)
        ).scalars()
    ]
    if proposal.kind in made:
        return f"This round already has its {proposal.kind}. Carry on with your recipe."
    if proposal.kind == "recipe":
        return None
    allowed = {m.model: m.reasoning_efforts for m in models_allowed()}
    if proposal.reasoning_effort not in allowed.get(proposal.model, []):
        return (
            f"{proposal.model} at {proposal.reasoning_effort} isn't allowed."
            " Choose from the models allowed."
        )
    return None


@router.post("/api/runs/rounds/{round_id}/proposal", operation_id="record_proposal")
def record_proposal(round_id: int, proposal: Proposal, conn: Conn) -> Stage:
    """Record the improver's proposal as waiting for a handler, changing nothing."""
    row = find_open(conn, round_id)
    refusal = refuse_proposal(conn, row, proposal)
    if refusal:
        raise HTTPException(400, refusal)
    stage = WAITING[proposal.kind]
    update_round(conn, round_id, stage=stage, proposal=proposal.model_dump_json())
    return stage  # type: ignore[return-value]


def next_version(conn: Connection, table: Any) -> int:
    """Return the number the next version of a configuration or recipe takes."""
    return conn.execute(select(func.max(table.c.version))).scalar_one() + 1


def save_approved(
    conn: Connection,
    row: RowMapping,
    proposal: ChangeProposal | RecipeProposal,
    handler_id: str,
) -> None:
    """Save an approved proposal: a change as a version under test, and a recipe as
    the one the next round follows."""
    made_by = {
        "proposed_by": f"The improver in round {row['round_id']}",
        "approver_id": handler_id,
        "created_at": db.now(),
        "round_id": row["round_id"],
    }
    values = proposal.model_dump(exclude={"kind"}) | made_by
    if proposal.kind == "recipe":
        version = next_version(conn, db.recipes)
        conn.execute(insert(db.recipes).values(version=version, **values))
        return
    version = next_version(conn, db.configurations)
    conn.execute(
        insert(db.configurations).values(
            version=version,
            based_on=row["base_version"],
            state="under_test",
            **values,
        )
    )
    update_round(conn, row["round_id"], version=version)


@router.post(
    "/api/runs/rounds/{round_id}/decisions", operation_id="record_round_decision"
)
def record_round_decision(round_id: int, answer: AnswerBy, conn: Conn) -> Stage:
    """Record a handler's approval or rejection of the proposal waiting, and save the
    version or the recipe it approves."""
    row = find_open(conn, round_id)
    if row["proposal"] is None:
        raise HTTPException(400, f"Round {round_id} has no proposal waiting.")
    if not answer.approved and not answer.reason.strip():
        raise HTTPException(400, "Say why, so the improver can propose something else.")
    conn.execute(
        insert(db.round_decisions).values(
            round_id=round_id,
            proposal=row["proposal"],
            at=db.now(),
            **answer.model_dump(),
        )
    )
    if answer.approved:
        proposal = PROPOSAL.validate_json(row["proposal"])
        save_approved(conn, row, proposal, answer.handler_id)
    update_round(conn, round_id, stage="improver_working", proposal=None)
    return "improver_working"


@router.get("/api/runs/rounds/{round_id}/spending", operation_id="get_round_spending")
def get_round_spending(round_id: int, conn: Reader) -> RoundSpending:
    """Get whether a round is still open and what's left of its spending limit."""
    row = conn.execute(
        select(db.rounds.c.stage, db.rounds.c.settings).where(
            db.rounds.c.round_id == round_id
        )
    ).first()
    if row is None:
        raise HTTPException(404, f"No round {round_id}")
    spent = spending.spent(conn, round_id)
    limit = Settings.model_validate_json(row.settings).spending_limit
    return RoundSpending(
        open=row.stage not in CLOSED, spent=spent, left=max(limit - spent, 0.0)
    )


def give_verdict(
    conn: Connection, row: RowMapping, version: int, given: Verdict
) -> RoundVerdict:
    """Keep a version, which becomes the current one, or roll it back, with the
    held-out scores before and after."""
    scores = version_scores(conn)
    base = row["base_version"]
    before, after = (scores.get((v, "held_out")) for v in (base, version))
    if given.kept:
        set_state(conn, base, "kept")
    set_state(conn, version, "current" if given.kept else "rolled_back")
    update_round(
        conn,
        row["round_id"],
        stage="verdict",
        kept=given.kept,
        why=given.why,
        held_out_before=before.model_dump_json() if before else None,
        held_out_after=after.model_dump_json() if after else None,
    )
    return RoundVerdict(
        **given.model_dump(),
        version=version,
        current_version=version if given.kept else base,
        held_out_before=before,
        held_out_after=after,
        evaluation_set_after=scores.get((version, "evaluation")),
    )


def to_evaluate(conn: Connection, row: RowMapping) -> int:
    """Return the version a round is to evaluate, or raise 400 when there's none."""
    version = version_under_test(conn, row)
    if version is None:
        raise HTTPException(
            400, "There's no new version to evaluate. Propose a change first."
        )
    return version


@router.post(
    "/api/runs/rounds/{round_id}/evaluation-check",
    operation_id="check_round_spending",
)
def check_round_spending(round_id: int, conn: Conn) -> EvaluationCheck:
    """Check that the new version's evaluations fit what's left of the round's limit,
    and roll the version back when they don't."""
    row = find_open(conn, round_id)
    version = to_evaluate(conn, row)
    sizes = conn.execute(
        select(db.labelled_claims.c.eval_set, func.count()).group_by(
            db.labelled_claims.c.eval_set
        )
    )
    claims = sum(size * RUNS_NEEDED[eval_set] for eval_set, size in sizes)
    model = find_version(conn, version).model
    current = find_version(conn, row["base_version"]).model
    estimate = spending.estimate(conn, model, current, claims)
    limit = Settings.model_validate_json(row["settings"]).spending_limit
    left = max(limit - spending.spent(conn, round_id), 0.0)
    likely = f"could cost about ${estimate:.2f}, and ${left:.2f} of the round's limit"
    if estimate <= left:
        return EvaluationCheck(affordable=True, why=f"Its evaluations {likely} is left")
    why = f"Its evaluations {likely} was left"
    give_verdict(conn, row, version, Verdict(kept=False, why=why))
    return EvaluationCheck(affordable=False, why=why)


@router.post("/api/runs/rounds/{round_id}/verdict", operation_id="record_verdict")
def record_verdict(round_id: int, conn: Conn) -> RoundVerdict:
    """Keep the version a round evaluated, or roll it back, by our rule."""
    row = find_open(conn, round_id)
    version = to_evaluate(conn, row)
    finished = conn.execute(
        select(func.count())
        .select_from(db.runs)
        .where(db.runs.c.config_version == version)
        .where(db.runs.c.round_id == round_id)
        .where(db.runs.c.status == "finished")
    ).scalar_one()
    if finished < EVALUATIONS:
        given = Verdict(kept=False, why=CUT_SHORT)
    else:
        scores = version_scores(conn)
        given = verdict(
            scores[(version, "held_out")],
            scores[(row["base_version"], "held_out")],
            Settings.model_validate_json(row["settings"]),
        )
    return give_verdict(conn, row, version, given)


@router.post(
    "/api/runs/rounds/{round_id}/improver-calls", operation_id="record_improver_call"
)
def record_improver_call(round_id: int, call: ImproverCall, conn: Conn) -> ImproverCall:
    """Record the tokens and cost of one of the improver's model calls."""
    find_open(conn, round_id)
    conn.execute(
        insert(db.improver_calls).values(
            round_id=round_id, at=db.now(), **call.model_dump()
        )
    )
    return call


@router.post("/api/runs/rounds/{round_id}/finish", operation_id="finish_round")
def finish_round(round_id: int, end: RoundEnd, conn: Conn) -> Stage:
    """Record that the improver has finished a round, or had to stop, and why. None of
    its evaluations can still be running."""
    stage: Stage = "stopped" if end.stopped else "finished"
    close(conn, find_open(conn, round_id), stage, end.note)
    conn.execute(
        update(db.runs)
        .where(db.runs.c.round_id == round_id)
        .where(db.runs.c.status == "running")
        .values(status="stopped", finished_at=db.now())
    )
    return stage


@router.post("/api/runs/rounds/stop", operation_id="stop_interrupted_rounds")
def stop_interrupted_rounds(before: StopBefore, conn: Conn) -> list[int]:
    """Stop any round a restart interrupted while it was working. One waiting for a
    handler stays waiting."""
    rows = (
        conn.execute(
            select(db.rounds)
            .where(db.rounds.c.stage.not_in([*CLOSED, *WAITING.values()]))
            .where(db.rounds.c.stage_at < before.started_before)
        )
        .mappings()
        .all()
    )
    for row in rows:
        close(conn, row, "stopped", RESTARTED)
    return [row["round_id"] for row in rows]


def decisions_by_round(conn: Connection) -> dict[int, list[RoundDecision]]:
    """Return each round's approvals and rejections, oldest first."""
    query = (
        select(db.round_decisions, db.handlers.c.name)
        .select_from(db.round_decisions.join(db.handlers))
        .order_by(db.round_decisions.c.decision_id)
    )
    decisions: dict[int, list[RoundDecision]] = {}
    for row in conn.execute(query).mappings():
        proposal = PROPOSAL.validate_json(row["proposal"])
        decisions.setdefault(row["round_id"], []).append(
            RoundDecision(
                kind=proposal.kind,
                proposal_reason=proposal.reason,
                approved=row["approved"],
                reason=row["reason"],
                handler=row["name"],
                at=row["at"],
            )
        )
    return decisions


def scores_in(record: str | None) -> VersionScores | None:
    """Read scores kept on a round."""
    return VersionScores.model_validate_json(record) if record else None


def all_rounds(conn: Connection) -> list[Round]:
    """Return every round, newest first, with its decisions and cost."""
    query = (
        select(
            db.rounds,
            db.handlers.c.name,
            db.configurations.c.model,
            db.configurations.c.reasoning_effort,
            db.configurations.c.reason,
        )
        .select_from(
            db.rounds.join(
                db.handlers, db.handlers.c.handler_id == db.rounds.c.started_by
            ).outerjoin(
                db.configurations,
                db.configurations.c.version == db.rounds.c.version,
            )
        )
        .order_by(db.rounds.c.round_id.desc())
    )
    rows = conn.execute(query).mappings().all()
    decisions = decisions_by_round(conn)
    costs = spending.costs_by_round(conn)
    return [
        Round.model_validate(
            {
                **row,
                "settings": Settings.model_validate_json(row["settings"]),
                "held_out_before": scores_in(row["held_out_before"]),
                "held_out_after": scores_in(row["held_out_after"]),
                "version_reason": row["reason"],
                "started_by": row["name"],
                "cost": costs.get(row["round_id"], spending.RoundCost()),
                "decisions": decisions.get(row["round_id"], []),
            }
        )
        for row in rows
    ]


@router.get("/api/rounds", operation_id="list_rounds")
def list_rounds(conn: Reader) -> list[Round]:
    """List the improver's rounds, newest first."""
    return all_rounds(conn)


def waiting_proposal(conn: Connection, round_id: int) -> ProposalView | None:
    """Return the proposal waiting in a round, as what it would change."""
    row = conn.execute(
        select(db.rounds.c.proposal, db.rounds.c.base_version).where(
            db.rounds.c.round_id == round_id
        )
    ).one()
    if row.proposal is None:
        return None
    proposal = PROPOSAL.validate_json(row.proposal)
    if proposal.kind == "recipe":
        recipe = latest_recipe(conn)
        return ProposalView(
            kind="recipe",
            reason=proposal.reason,
            base_version=recipe["version"],
            model=None,
            reasoning_effort=None,
            model_before=None,
            reasoning_effort_before=None,
            changes=diff(recipe["recipe"], proposal.recipe),
        )
    base = find_version(conn, row.base_version)
    return ProposalView(
        kind="change",
        reason=proposal.reason,
        base_version=base.version,
        model=proposal.model,
        reasoning_effort=proposal.reasoning_effort,
        model_before=base.model,
        reasoning_effort_before=base.reasoning_effort,
        changes=diff(base.instructions, proposal.instructions),
    )


@router.get("/api/rounds/{round_id}", operation_id="get_round")
def get_round(round_id: int, conn: Reader) -> RoundDetail:
    """Get one round, with the proposal waiting for a handler."""
    for found in all_rounds(conn):
        if found.round_id == round_id:
            return RoundDetail(
                **found.model_dump(), proposal=waiting_proposal(conn, round_id)
            )
    raise HTTPException(404, f"No round {round_id}")


@router.post("/api/rounds", operation_id="start_round", status_code=202)
def start_round(
    handler: Annotated[Handler, Depends(senior_to("start a round"))],
) -> RoundStarted:
    """Start a round of the improver through the agent's service."""
    return RoundStarted(**agent_service.start_round(handler.handler_id))


@router.post(
    "/api/rounds/{round_id}/decision", operation_id="decide_proposal", status_code=202
)
def decide_proposal(
    round_id: int,
    answer: Answer,
    handler: Annotated[
        Handler, Depends(senior_to("approve or reject the improver's proposals"))
    ],
) -> RoundStarted:
    """Pass the signed-in handler's approval or rejection to the agent's service,
    which records it and carries the round on."""
    agent_service.decide_proposal(
        round_id, {"handler_id": handler.handler_id, **answer.model_dump()}
    )
    return RoundStarted(round_id=round_id)


@router.post("/api/rounds/{round_id}/stop", operation_id="stop_round")
def stop_round(
    round_id: int,
    handler: Annotated[Handler, Depends(senior_to("stop a round"))],
    conn: Conn,
    background: BackgroundTasks,
) -> RoundStarted:
    """Stop an open round, and tell the agent's service once that is saved."""
    row = find_open(conn, round_id)
    close(conn, row, "stopped", f"{handler.name} stopped it")
    background.add_task(agent_service.tell_about_stop, round_id, row["thread_id"])
    return RoundStarted(round_id=round_id)
