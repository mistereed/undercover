"""The UnderCover backend."""

import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path
from typing import Annotated, Any, Literal

from fastapi import BackgroundTasks, Depends, FastAPI, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import Connection, RowMapping, func, insert, select, update

from backend import agent_service, db, scoring
from backend.payout import Benefit, Line, Payout, work_out_payout
from backend.records import DOCUMENTS, PAYOUT_LIMIT, policy_wording, sections
from backend.scoring import Measures
from backend.seed import seed_if_missing

INSTRUCTIONS = Path(__file__).parent / "instructions"
TRIES = 2
MOST_AT_ONCE = 25
EvalSet = Literal["evaluation", "held_out"]


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    seed_if_missing()
    yield


app = FastAPI(title="UnderCover", lifespan=lifespan)
Conn = Annotated[Connection, Depends(db.session, scope="function")]
Reader = Annotated[Connection, Depends(db.reading, scope="function")]


class ClaimSummary(BaseModel):
    claim_id: str
    customer_name: str
    claim_type: str
    submitted_on: str
    amount_claimed: float
    status: str
    decision: str | None
    payout: float | None


class Decision(BaseModel):
    decision: str
    payout: float
    reason: str
    policy_section: str
    decided_at: str | None


class Step(BaseModel):
    kind: str
    text: str
    at: str


class Payment(BaseModel):
    amount: float
    signed_off_by: str | None
    signed_off_at: str | None
    paid_at: str


class SignOffRecord(BaseModel):
    signed_off_by: str
    signed_off_at: str


class ClaimDetail(BaseModel):
    claim_id: str
    evaluation_id: int | None
    status: str
    thread_id: str | None
    sign_off: SignOffRecord | None
    claim: dict[str, Any]
    policy: dict[str, Any]
    customer: dict[str, Any]
    decision: Decision | None
    steps: list[Step]
    payment: Payment | None


class Handler(BaseModel):
    handler_id: str
    name: str
    role: str
    can_approve_over_limit: bool


class Document(BaseModel):
    text: str


class Instructions(BaseModel):
    claim: str


class Section(BaseModel):
    number: int
    title: str


class SectionText(Section):
    text: str


class NewDispatch(BaseModel):
    n: int = Field(ge=1, le=MOST_AT_ONCE)
    model: str = Field(min_length=1)
    reasoning_effort: str = Field(min_length=1)
    claim_ids: list[str]


class NewDispatchStart(BaseModel):
    n: int = Field(ge=1, le=MOST_AT_ONCE)


class Started(BaseModel):
    n: int


class NewEvaluation(BaseModel):
    n: int = Field(ge=1, le=MOST_AT_ONCE)
    model: str = Field(min_length=1)
    reasoning_effort: str = Field(min_length=1)
    eval_set: EvalSet
    tiny: bool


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
    model_cost: float
    seconds: float


class EvaluationSummary(BaseModel):
    run: Run
    measures: Measures


class EvaluationDetail(EvaluationSummary):
    claims: list[EvaluationClaim]
    model_cost: float


class Release(BaseModel):
    reason: str = Field(min_length=1)


class NewStart(BaseModel):
    thread_id: str = Field(min_length=1)


class NewStep(BaseModel):
    kind: Literal["message", "tool_call", "tool_result"]
    text: str = Field(min_length=1)


class NewDecision(BaseModel):
    decision: Literal["approve", "decline", "refer"]
    payout: float = Field(ge=0)
    reason: str = Field(min_length=1)
    policy_section: str = Field(min_length=1)


class NewPayment(BaseModel):
    amount: float = Field(gt=0)


class SignOff(BaseModel):
    handler_id: str


class ModelCall(BaseModel):
    run_id: int | None
    input_tokens: int = Field(ge=0)
    output_tokens: int = Field(ge=0)
    cost: float = Field(ge=0)


class ClaimWork(BaseModel):
    run_id: int | None
    started_at: str = Field(min_length=1)
    seconds: float = Field(ge=0)


class PayoutRequest(BaseModel):
    benefit: Benefit
    lines: list[Line]
    paid_by_others: float = Field(ge=0)


QUEUE_QUERY = (
    select(
        db.claims.c.claim_id,
        db.customers.c.name.label("customer_name"),
        db.claims.c.claim_type,
        db.claims.c.submitted_on,
        db.claims.c.amount_claimed,
        db.claims.c.status,
        db.claims.c.decision,
        db.claims.c.payout,
    )
    .select_from(db.claims.join(db.customers))
    .where(db.claims.c.evaluation_id.is_(None))
    .order_by(db.claims.c.position)
)

RECORD_TABLES = {"policy": db.policies, "customer": db.customers}


def find_claim(conn: Connection, claim_id: str) -> RowMapping:
    """Return a claim's row, or raise 404."""
    row = (
        conn.execute(select(db.claims).where(db.claims.c.claim_id == claim_id))
        .mappings()
        .first()
    )
    if row is None:
        raise HTTPException(404, f"No claim {claim_id}")
    return row


def find_record(conn: Connection, kind: str, record_id: str) -> dict[str, Any]:
    """Return a policy's or a customer's record, or raise 404."""
    table = RECORD_TABLES[kind]
    record = conn.execute(
        select(table.c.record).where(table.primary_key.columns[0] == record_id)
    ).scalar()
    if record is None:
        raise HTTPException(404, f"No {kind} {record_id}")
    return json.loads(record)


def find_payment(conn: Connection, claim_id: str) -> Payment | None:
    """Return a claim's payment, with the name of the handler who signed it off."""
    query = (
        select(
            db.payments.c.amount,
            db.handlers.c.name.label("signed_off_by"),
            db.payments.c.signed_off_at,
            db.payments.c.paid_at,
        )
        .select_from(db.payments.outerjoin(db.handlers))
        .where(db.payments.c.claim_id == claim_id)
    )
    row = conn.execute(query).mappings().first()
    return Payment(**row) if row else None


CLAIM_QUERY = select(
    db.claims,
    db.policies.c.record.label("policy_record"),
    db.customers.c.record.label("customer_record"),
    db.handlers.c.name.label("signed_off_name"),
).select_from(
    db.claims.join(db.policies)
    .join(db.customers)
    .outerjoin(db.handlers, db.handlers.c.handler_id == db.claims.c.signed_off_by)
)


def claim_detail(conn: Connection, claim_id: str) -> ClaimDetail:
    """Assemble a claim with its policy, customer, decision, steps and payment, in
    three queries, as each is a round trip to Supabase."""
    row = (
        conn.execute(CLAIM_QUERY.where(db.claims.c.claim_id == claim_id))
        .mappings()
        .first()
    )
    if row is None:
        raise HTTPException(404, f"No claim {claim_id}")
    steps = conn.execute(
        select(db.steps.c.kind, db.steps.c.text, db.steps.c.at)
        .where(db.steps.c.claim_id == claim_id)
        .order_by(db.steps.c.step_id)
    ).mappings()
    decision = None
    if row["decision"] is not None:
        decision = Decision(
            decision=row["decision"],
            payout=row["payout"],
            reason=row["reason"],
            policy_section=row["policy_section"],
            decided_at=row["decided_at"],
        )
    sign_off = None
    if row["signed_off_name"] is not None:
        sign_off = SignOffRecord(
            signed_off_by=row["signed_off_name"], signed_off_at=row["signed_off_at"]
        )
    return ClaimDetail(
        claim_id=claim_id,
        evaluation_id=row["evaluation_id"],
        status=row["status"],
        thread_id=row["thread_id"],
        sign_off=sign_off,
        claim=json.loads(row["record"]),
        policy=json.loads(row["policy_record"]),
        customer=json.loads(row["customer_record"]),
        decision=decision,
        steps=[Step(**s) for s in steps],
        payment=find_payment(conn, claim_id),
    )


def set_claim(conn: Connection, claim_id: str, **values: Any) -> None:
    """Change some of a claim's columns."""
    conn.execute(
        update(db.claims).where(db.claims.c.claim_id == claim_id).values(**values)
    )


def add_claim_step(conn: Connection, claim_id: str, step: Step) -> None:
    """Record one step on a claim."""
    conn.execute(insert(db.steps).values(claim_id=claim_id, **step.model_dump()))


@app.get("/api/health", operation_id="health")
def health() -> dict[str, str]:
    """Check that the backend is running."""
    return {"status": "ok"}


@app.get("/api/claims", operation_id="list_claims")
def list_claims(conn: Reader) -> list[ClaimSummary]:
    """List every claim in the queue in order, with where it stands, and no copies."""
    return [ClaimSummary(**r) for r in conn.execute(QUEUE_QUERY).mappings()]


@app.get("/api/claims/{claim_id}", operation_id="get_claim")
def get_claim(claim_id: str, conn: Reader) -> ClaimDetail:
    """Get one claim in full, with its policy, customer, decision, steps and payment."""
    return claim_detail(conn, claim_id)


@app.get("/api/policies/{policy_id}", operation_id="get_policy")
def get_policy(policy_id: str, conn: Reader) -> dict[str, Any]:
    """Get one policy: its plan, add-ons, purchase date, trip and travelers."""
    return find_record(conn, "policy", policy_id)


@app.post("/api/policies/{policy_id}/payout", operation_id="work_out_payout")
def calculate_payout(policy_id: str, request: PayoutRequest, conn: Reader) -> Payout:
    """Work out the payout on an approved claim under this policy."""
    policy = find_record(conn, "policy", policy_id)
    return work_out_payout(
        policy, request.benefit, request.lines, request.paid_by_others
    )


@app.get("/api/customers/{customer_id}", operation_id="get_customer")
def get_customer(customer_id: str, conn: Reader) -> dict[str, Any]:
    """Get one customer, with their earlier claims."""
    return find_record(conn, "customer", customer_id)


@app.get("/api/policy-wording", operation_id="get_policy_wording")
def get_policy_wording() -> Document:
    """Get the policy wording, the contract with the customer."""
    return Document(text=policy_wording())


@app.get("/api/handlers", operation_id="list_handlers")
def list_handlers(conn: Reader) -> list[Handler]:
    """List the claims handlers."""
    rows = conn.execute(select(db.handlers).order_by(db.handlers.c.handler_id))
    return [Handler(**r) for r in rows.mappings()]


@app.get("/api/instructions", operation_id="get_instructions")
def get_instructions() -> Instructions:
    """Get the claim agent's instructions for working a claim."""
    return Instructions(claim=(INSTRUCTIONS / "claim.md").read_text(encoding="utf-8"))


def document_sections(name: str) -> list[tuple[int, str, str]]:
    """Return a document's sections, or raise 404 for an unknown document."""
    if name not in DOCUMENTS:
        raise HTTPException(404, f"No document {name}; try {', '.join(DOCUMENTS)}")
    return sections(name)


@app.get("/api/documents/{name}/sections", operation_id="list_sections")
def list_sections(name: str) -> list[Section]:
    """List the numbered sections of the policy wording or the claims manual."""
    return [Section(number=n, title=t) for n, t, _ in document_sections(name)]


@app.get("/api/documents/{name}/sections/{number}", operation_id="read_section")
def read_section(name: str, number: int) -> SectionText:
    """Read one numbered section of the policy wording or the claims manual."""
    for n, title, text in document_sections(name):
        if n == number:
            return SectionText(number=n, title=title, text=text)
    raise HTTPException(404, f"No section {number} in {name}")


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


def open_run(conn: Connection, **values: Any) -> int:
    """Record a new run as running and return its id."""
    return conn.execute(
        insert(db.runs)
        .values(status="running", started_at=db.now(), **values)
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


@app.post("/api/runs/dispatches", operation_id="open_dispatch")
def open_dispatch(new: NewDispatch, conn: Conn) -> Run:
    """Record a dispatch as it starts, with its N, model and the claims it works."""
    for claim_id in new.claim_ids:
        find_claim(conn, claim_id)
    run_id = open_run(conn, kind="dispatch", **new.model_dump(exclude={"claim_ids"}))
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


@app.post("/api/runs/evaluations", operation_id="open_evaluation")
def open_evaluation(new: NewEvaluation, conn: Conn) -> Run:
    """Record an evaluation as it starts and make the copies of the claims it works."""
    run_id = open_run(conn, kind="evaluation", **new.model_dump())
    add_run_claims(conn, run_id, make_copies(conn, run_id, new.eval_set, new.tiny))
    return find_run(conn, run_id)


@app.post("/api/runs/{run_id}/finish", operation_id="finish_run")
def finish_run(run_id: int, conn: Conn) -> Run:
    """Mark a dispatch or evaluation finished once its claims are worked."""
    if find_run(conn, run_id).status != "running":
        raise HTTPException(409, f"Run {run_id} isn't running")
    conn.execute(
        update(db.runs)
        .where(db.runs.c.run_id == run_id)
        .values(status="finished", finished_at=db.now())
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


@app.post("/api/runs/stop", operation_id="stop_running_runs")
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


@app.post("/api/dispatches", operation_id="start_dispatch", status_code=202)
def start_dispatch(start: NewDispatchStart) -> Started:
    """Start a dispatch of up to N claim agents at once through the agent's service."""
    return Started(**agent_service.start_dispatch(start.n))


@app.post("/api/evaluations", operation_id="start_evaluation", status_code=202)
def start_evaluation(start: NewEvaluationStart) -> StartedEvaluation:
    """Start an evaluation of a labelled set, or its tiny five, through the service."""
    return StartedEvaluation(
        **agent_service.start_evaluation(start.eval_set, start.tiny, start.n)
    )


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
    handler's, the scores, and the model cost and time of each."""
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
        )
        .select_from(
            db.run_claims.join(db.claims)
            .join(db.customers)
            .join(
                db.handler_decisions,
                db.handler_decisions.c.claim_id == db.claims.c.source_claim_id,
            )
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
            )
            for c in claims
        ],
        run_seconds(run),
    )


@app.get("/api/evaluations", operation_id="list_evaluations")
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


@app.get("/api/evaluations/{run_id}", operation_id="get_evaluation")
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
    )


@app.get("/api/dispatches/latest", operation_id="get_latest_dispatch")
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


def require_status(row: RowMapping, *allowed: str) -> None:
    """Raise 409 unless the claim is in one of the allowed states."""
    if row["status"] not in allowed:
        raise HTTPException(409, f"Claim {row['claim_id']} is {row['status']}")


def pay(conn: Connection, row: RowMapping, amount: float) -> None:
    """Record the payment, with any sign-off, and mark the claim decided."""
    when = db.now()
    conn.execute(
        insert(db.payments).values(
            claim_id=row["claim_id"],
            amount=amount,
            signed_off_by=row["signed_off_by"],
            signed_off_at=row["signed_off_at"],
            paid_at=when,
        )
    )
    set_claim(conn, row["claim_id"], status="decided", decided_at=when)


@app.post("/api/claims/{claim_id}/start", operation_id="start_claim")
def start_claim(claim_id: str, start: NewStart, conn: Conn) -> ClaimDetail:
    """Start work on a waiting claim in an agent's thread, which puts it in progress."""
    require_status(find_claim(conn, claim_id), "waiting")
    set_claim(conn, claim_id, status="in_progress", thread_id=start.thread_id)
    return claim_detail(conn, claim_id)


def release_to(row: RowMapping) -> tuple[str, str]:
    """Say where a claim in progress goes when work on it fails, and why."""
    if row["decision"] == "approve":
        return "awaiting_sign_off", "Left for a handler to check and sign off"
    if row["attempts"] + 1 >= TRIES:
        return "needs_handler", f"Left for a handler after {TRIES} tries"
    return "waiting", "Put back in the queue to try again"


@app.post("/api/claims/{claim_id}/release", operation_id="release_claim")
def release_claim(claim_id: str, release: Release, conn: Conn) -> ClaimDetail:
    """Release a claim whose work failed: back to the queue, or left for a handler."""
    row = find_claim(conn, claim_id)
    require_status(row, "in_progress")
    status, outcome = release_to(row)
    set_claim(conn, claim_id, status=status, attempts=db.claims.c.attempts + 1)
    text = f"{outcome}. What went wrong: {release.reason}"
    add_claim_step(conn, claim_id, Step(kind="message", text=text, at=db.now()))
    return claim_detail(conn, claim_id)


@app.post("/api/claims/{claim_id}/steps", operation_id="add_step")
def add_step(claim_id: str, step: NewStep, conn: Conn) -> Step:
    """Add a step the agent took on a claim it has started."""
    row = find_claim(conn, claim_id)
    require_status(row, "in_progress", "awaiting_sign_off", "decided")
    recorded = Step(kind=step.kind, text=step.text, at=db.now())
    add_claim_step(conn, claim_id, recorded)
    return recorded


def require_run(conn: Connection, run_id: int | None) -> None:
    """Raise 404 unless there's no run or the run exists."""
    if run_id is None:
        return
    found = conn.execute(select(db.runs.c.run_id).where(db.runs.c.run_id == run_id))
    if found.scalar() is None:
        raise HTTPException(404, f"No run {run_id}")


@app.post("/api/claims/{claim_id}/model-calls", operation_id="record_model_call")
def record_model_call(claim_id: str, call: ModelCall, conn: Conn) -> ModelCall:
    """Record one model call on a claim: its tokens and cost, with its run or none."""
    find_claim(conn, claim_id)
    require_run(conn, call.run_id)
    conn.execute(
        insert(db.model_calls).values(
            claim_id=claim_id, at=db.now(), **call.model_dump()
        )
    )
    return call


@app.post("/api/claims/{claim_id}/work", operation_id="record_claim_work")
def record_claim_work(claim_id: str, work: ClaimWork, conn: Conn) -> ClaimWork:
    """Record a stretch of the agent's work on a claim, with its run or none."""
    find_claim(conn, claim_id)
    require_run(conn, work.run_id)
    conn.execute(insert(db.claim_work).values(claim_id=claim_id, **work.model_dump()))
    return work


@app.post("/api/claims/{claim_id}/decision", operation_id="record_decision")
def record_decision(claim_id: str, new: NewDecision, conn: Conn) -> ClaimDetail:
    """Record the decision on a claim in progress: approve, decline or refer."""
    row = find_claim(conn, claim_id)
    payout = round(new.payout, 2)
    if row["decision"] is not None:
        recorded = (
            row["decision"],
            row["payout"],
            row["reason"],
            row["policy_section"],
        )
        if recorded == (new.decision, payout, new.reason, new.policy_section):
            return claim_detail(conn, claim_id)
        raise HTTPException(409, f"Claim {claim_id} already has a decision")
    require_status(row, "in_progress")
    if new.decision != "approve" and payout != 0:
        raise HTTPException(422, f"A {new.decision} has a payout of $0")
    status, decided_at = "in_progress", None
    if new.decision != "approve":
        status, decided_at = "decided", db.now()
    elif payout > PAYOUT_LIMIT:
        status = "awaiting_sign_off"
    set_claim(
        conn,
        claim_id,
        status=status,
        decision=new.decision,
        payout=payout,
        reason=new.reason,
        policy_section=new.policy_section,
        decided_at=decided_at,
    )
    return claim_detail(conn, claim_id)


@app.post("/api/claims/{claim_id}/payment", operation_id="pay_claim")
def pay_claim(claim_id: str, payment: NewPayment, conn: Conn) -> ClaimDetail:
    """Pay an approved claim its payout; over the limit, only a sign-off pays."""
    row = find_claim(conn, claim_id)
    amount = round(payment.amount, 2)
    paid = conn.execute(
        select(db.payments.c.amount).where(db.payments.c.claim_id == claim_id)
    ).scalar()
    if paid is not None:
        if paid == amount:
            return claim_detail(conn, claim_id)
        raise HTTPException(409, f"Claim {claim_id} is already paid ${paid:,.2f}")
    signed_off = row["signed_off_by"] is not None
    if (amount > PAYOUT_LIMIT and not signed_off) or row[
        "status"
    ] == "awaiting_sign_off":
        raise HTTPException(
            403,
            f"A payout over ${PAYOUT_LIMIT:,.2f} needs a handler's sign-off."
            " The payment waits for a handler.",
        )
    require_status(row, "in_progress")
    if row["decision"] != "approve":
        raise HTTPException(409, f"Claim {claim_id} has no approval to pay")
    if amount != row["payout"]:
        raise HTTPException(
            409, f"The approved payout is ${row['payout']:,.2f}, not ${amount:,.2f}"
        )
    pay(conn, row, amount)
    return claim_detail(conn, claim_id)


@app.post("/api/claims/{claim_id}/sign-off", operation_id="sign_off_claim")
def sign_off_claim(
    claim_id: str, sign_off: SignOff, conn: Conn, background: BackgroundTasks
) -> ClaimDetail:
    """Sign off a payout as a handler, so the agent can pay it."""
    row = find_claim(conn, claim_id)
    if row["evaluation_id"] is not None:
        raise HTTPException(
            409, f"{claim_id} is a copy in evaluation {row['evaluation_id']}"
        )
    require_status(row, "awaiting_sign_off")
    handler = (
        conn.execute(
            select(db.handlers).where(db.handlers.c.handler_id == sign_off.handler_id)
        )
        .mappings()
        .first()
    )
    if handler is None:
        raise HTTPException(404, f"No handler {sign_off.handler_id}")
    if not handler["can_approve_over_limit"]:
        raise HTTPException(403, f"{handler['name']} can't sign off over the limit")
    when = db.now()
    set_claim(
        conn,
        claim_id,
        status="in_progress",
        signed_off_by=sign_off.handler_id,
        signed_off_at=when,
    )
    text = f"Signed off by {handler['name']}. The agent pays it next."
    add_claim_step(conn, claim_id, Step(kind="message", text=text, at=when))
    background.add_task(agent_service.tell_about_sign_off, claim_id)
    return claim_detail(conn, claim_id)
