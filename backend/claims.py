"""The claims, with the policies, customers and documents behind them: where each claim
stands, the agent's decision, the sign-off and the payment."""

import json
from typing import Annotated, Any, Literal

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import Connection, RowMapping, insert, select, update

from backend import agent_service, db
from backend.auth import Handler, senior_to
from backend.db import Conn, Reader
from backend.payout import Benefit, Line, Payout, work_out_payout
from backend.records import DOCUMENTS, policy_wording, sections
from backend.settings import current_settings

TRIES = 2

router = APIRouter()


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
    approval_limit: float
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


class Document(BaseModel):
    text: str


class Section(BaseModel):
    number: int
    title: str


class SectionText(Section):
    text: str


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
            approval_limit=row["approval_limit"],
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


@router.get("/api/claims", operation_id="list_claims")
def list_claims(conn: Reader) -> list[ClaimSummary]:
    """List every claim in the queue in order, with where it stands, and no copies."""
    return [ClaimSummary(**r) for r in conn.execute(QUEUE_QUERY).mappings()]


@router.get("/api/claims/{claim_id}", operation_id="get_claim")
def get_claim(claim_id: str, conn: Reader) -> ClaimDetail:
    """Get one claim in full, with its policy, customer, decision, steps and payment."""
    return claim_detail(conn, claim_id)


@router.get("/api/policies/{policy_id}", operation_id="get_policy")
def get_policy(policy_id: str, conn: Reader) -> dict[str, Any]:
    """Get one policy: its plan, add-ons, purchase date, trip and travelers."""
    return find_record(conn, "policy", policy_id)


@router.post("/api/policies/{policy_id}/payout", operation_id="work_out_payout")
def calculate_payout(policy_id: str, request: PayoutRequest, conn: Reader) -> Payout:
    """Work out the payout on an approved claim under this policy."""
    policy = find_record(conn, "policy", policy_id)
    return work_out_payout(
        policy,
        request.benefit,
        request.lines,
        request.paid_by_others,
        current_settings(conn).approval_limit,
    )


@router.get("/api/customers/{customer_id}", operation_id="get_customer")
def get_customer(customer_id: str, conn: Reader) -> dict[str, Any]:
    """Get one customer, with their earlier claims."""
    return find_record(conn, "customer", customer_id)


@router.get("/api/policy-wording", operation_id="get_policy_wording")
def get_policy_wording() -> Document:
    """Get the policy wording, the contract with the customer."""
    return Document(text=policy_wording())


@router.get("/api/handlers", operation_id="list_handlers")
def list_handlers(conn: Reader) -> list[Handler]:
    """List the claims handlers."""
    rows = conn.execute(select(db.handlers).order_by(db.handlers.c.handler_id))
    return [Handler(**r) for r in rows.mappings()]


def document_sections(name: str) -> list[tuple[int, str, str]]:
    """Return a document's sections, or raise 404 for an unknown document."""
    if name not in DOCUMENTS:
        raise HTTPException(404, f"No document {name}; try {', '.join(DOCUMENTS)}")
    return sections(name)


@router.get("/api/documents/{name}/sections", operation_id="list_sections")
def list_sections(name: str) -> list[Section]:
    """List the numbered sections of the policy wording or the claims manual."""
    return [Section(number=n, title=t) for n, t, _ in document_sections(name)]


@router.get("/api/documents/{name}/sections/{number}", operation_id="read_section")
def read_section(name: str, number: int) -> SectionText:
    """Read one numbered section of the policy wording or the claims manual."""
    for n, title, text in document_sections(name):
        if n == number:
            return SectionText(number=n, title=title, text=text)
    raise HTTPException(404, f"No section {number} in {name}")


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


@router.post("/api/claims/{claim_id}/start", operation_id="start_claim")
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


@router.post("/api/claims/{claim_id}/release", operation_id="release_claim")
def release_claim(claim_id: str, release: Release, conn: Conn) -> ClaimDetail:
    """Release a claim whose work failed: back to the queue, or left for a handler."""
    row = find_claim(conn, claim_id)
    require_status(row, "in_progress")
    status, outcome = release_to(row)
    set_claim(conn, claim_id, status=status, attempts=db.claims.c.attempts + 1)
    text = f"{outcome}. What went wrong: {release.reason}"
    add_claim_step(conn, claim_id, Step(kind="message", text=text, at=db.now()))
    return claim_detail(conn, claim_id)


@router.post("/api/claims/{claim_id}/steps", operation_id="add_step")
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


@router.post("/api/claims/{claim_id}/model-calls", operation_id="record_model_call")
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


@router.post("/api/claims/{claim_id}/work", operation_id="record_claim_work")
def record_claim_work(claim_id: str, work: ClaimWork, conn: Conn) -> ClaimWork:
    """Record a stretch of the agent's work on a claim, with its run or none."""
    find_claim(conn, claim_id)
    require_run(conn, work.run_id)
    conn.execute(insert(db.claim_work).values(claim_id=claim_id, **work.model_dump()))
    return work


@router.post("/api/claims/{claim_id}/decision", operation_id="record_decision")
def record_decision(claim_id: str, new: NewDecision, conn: Conn) -> ClaimDetail:
    """Record the decision on a claim in progress, with the approval limit in force."""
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
    limit = current_settings(conn).approval_limit
    status, decided_at = "in_progress", None
    if new.decision != "approve":
        status, decided_at = "decided", db.now()
    elif payout > limit:
        status = "awaiting_sign_off"
    set_claim(
        conn,
        claim_id,
        status=status,
        decision=new.decision,
        payout=payout,
        reason=new.reason,
        policy_section=new.policy_section,
        approval_limit=limit,
        decided_at=decided_at,
    )
    return claim_detail(conn, claim_id)


@router.post("/api/claims/{claim_id}/payment", operation_id="pay_claim")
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
    limit = row["approval_limit"]
    if limit is None:
        limit = current_settings(conn).approval_limit
    signed_off = row["signed_off_by"] is not None
    if (amount > limit and not signed_off) or row["status"] == "awaiting_sign_off":
        raise HTTPException(
            403,
            f"A payout over ${limit:,.2f} needs a handler's sign-off."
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


@router.post("/api/claims/{claim_id}/sign-off", operation_id="sign_off_claim")
def sign_off_claim(
    claim_id: str,
    handler: Annotated[Handler, Depends(senior_to("sign off payouts over the limit"))],
    conn: Conn,
    background: BackgroundTasks,
) -> ClaimDetail:
    """Sign off a payout as the signed-in handler, so the agent can pay it."""
    row = find_claim(conn, claim_id)
    if row["evaluation_id"] is not None:
        raise HTTPException(
            409, f"{claim_id} is a copy in evaluation {row['evaluation_id']}"
        )
    require_status(row, "awaiting_sign_off")
    when = db.now()
    set_claim(
        conn,
        claim_id,
        status="in_progress",
        signed_off_by=handler.handler_id,
        signed_off_at=when,
    )
    text = f"Signed off by {handler.name}. The agent pays it next."
    add_claim_step(conn, claim_id, Step(kind="message", text=text, at=when))
    background.add_task(agent_service.tell_about_sign_off, claim_id)
    return claim_detail(conn, claim_id)
