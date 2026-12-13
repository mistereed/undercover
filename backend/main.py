"""The UnderCover backend."""

import json
import sqlite3
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Any, Literal

from fastapi import Depends, FastAPI, HTTPException
from pydantic import BaseModel, Field

from backend import db
from backend.payout import Benefit, Line, Payout, work_out_payout
from backend.records import DOCUMENTS, PAYOUT_LIMIT, policy_wording, sections
from backend.seed import seed_if_missing

INSTRUCTIONS = Path(__file__).parent / "instructions"
TRIES = 2


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    seed_if_missing()
    yield


app = FastAPI(title="UnderCover", lifespan=lifespan)
Conn = Annotated[sqlite3.Connection, Depends(db.session)]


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


class ClaimDetail(BaseModel):
    claim_id: str
    status: str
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
    queue: str
    claim: str


class Section(BaseModel):
    number: int
    title: str


class SectionText(Section):
    text: str


class TodoItem(BaseModel):
    text: str = Field(min_length=1)
    status: Literal["to_do", "in_progress", "done", "left_for_handler"]


class Todos(BaseModel):
    todos: list[TodoItem]


class NewRun(BaseModel):
    cap: int = Field(ge=1)


class Summary(BaseModel):
    summary: str = Field(min_length=1)


class Run(BaseModel):
    run_id: int
    cap: int
    todos: list[TodoItem]
    summary: str | None
    started_at: str
    finished_at: str | None


class Release(BaseModel):
    reason: str = Field(min_length=1)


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


class PayoutRequest(BaseModel):
    benefit: Benefit
    lines: list[Line]
    paid_by_others: float = Field(ge=0)


QUEUE_QUERY = """
SELECT claim_id, customers.name AS customer_name, claim_type, submitted_on,
       amount_claimed, status, decision, payout
FROM claims JOIN customers USING (customer_id)
ORDER BY position
"""

STEPS_QUERY = "SELECT kind, text, at FROM steps WHERE claim_id = ? ORDER BY step_id"

PAYMENT_QUERY = """
SELECT amount, handlers.name AS signed_off_by, signed_off_at, paid_at
FROM payments LEFT JOIN handlers ON handlers.handler_id = payments.signed_off_by
WHERE claim_id = ?
"""

RECORD_QUERIES = {
    "policy": "SELECT record FROM policies WHERE policy_id = ?",
    "customer": "SELECT record FROM customers WHERE customer_id = ?",
}


def find_claim(conn: sqlite3.Connection, claim_id: str) -> sqlite3.Row:
    """Return a claim's row, or raise 404."""
    row = conn.execute(
        "SELECT * FROM claims WHERE claim_id = ?", (claim_id,)
    ).fetchone()
    if row is None:
        raise HTTPException(404, f"No claim {claim_id}")
    return row


def find_record(conn: sqlite3.Connection, kind: str, record_id: str) -> dict[str, Any]:
    """Return a policy's or a customer's record, or raise 404."""
    row = conn.execute(RECORD_QUERIES[kind], (record_id,)).fetchone()
    if row is None:
        raise HTTPException(404, f"No {kind} {record_id}")
    return json.loads(row["record"])


def claim_detail(conn: sqlite3.Connection, claim_id: str) -> ClaimDetail:
    """Assemble a claim with its policy, customer, decision, steps and payment."""
    row = find_claim(conn, claim_id)
    steps = conn.execute(STEPS_QUERY, (claim_id,)).fetchall()
    payment = conn.execute(PAYMENT_QUERY, (claim_id,)).fetchone()
    decision = None
    if row["decision"] is not None:
        decision = Decision(
            decision=row["decision"],
            payout=row["payout"],
            reason=row["reason"],
            policy_section=row["policy_section"],
            decided_at=row["decided_at"],
        )
    return ClaimDetail(
        claim_id=claim_id,
        status=row["status"],
        claim=json.loads(row["record"]),
        policy=find_record(conn, "policy", row["policy_id"]),
        customer=find_record(conn, "customer", row["customer_id"]),
        decision=decision,
        steps=[Step(**dict(s)) for s in steps],
        payment=Payment(**dict(payment)) if payment else None,
    )


@app.get("/api/health", operation_id="health")
def health() -> dict[str, str]:
    """Check that the backend is running."""
    return {"status": "ok"}


@app.get("/api/claims", operation_id="list_claims")
def list_claims(conn: Conn) -> list[ClaimSummary]:
    """List every claim in queue order, with where it stands."""
    return [ClaimSummary(**dict(r)) for r in conn.execute(QUEUE_QUERY).fetchall()]


@app.get("/api/claims/{claim_id}", operation_id="get_claim")
def get_claim(claim_id: str, conn: Conn) -> ClaimDetail:
    """Get one claim in full, with its policy, customer, decision, steps and payment."""
    return claim_detail(conn, claim_id)


@app.get("/api/policies/{policy_id}", operation_id="get_policy")
def get_policy(policy_id: str, conn: Conn) -> dict[str, Any]:
    """Get one policy: its plan, add-ons, purchase date, trip and travelers."""
    return find_record(conn, "policy", policy_id)


@app.get("/api/customers/{customer_id}", operation_id="get_customer")
def get_customer(customer_id: str, conn: Conn) -> dict[str, Any]:
    """Get one customer, with their earlier claims."""
    return find_record(conn, "customer", customer_id)


@app.post("/api/policies/{policy_id}/payout", operation_id="work_out_payout")
def calculate_payout(policy_id: str, request: PayoutRequest, conn: Conn) -> Payout:
    """Work out the payout on an approved claim under this policy."""
    policy = find_record(conn, "policy", policy_id)
    return work_out_payout(
        policy, request.benefit, request.lines, request.paid_by_others
    )


@app.get("/api/policy-wording", operation_id="get_policy_wording")
def get_policy_wording() -> Document:
    """Get the policy wording, the contract with the customer."""
    return Document(text=policy_wording())


@app.get("/api/handlers", operation_id="list_handlers")
def list_handlers(conn: Conn) -> list[Handler]:
    """List the claims handlers."""
    rows = conn.execute("SELECT * FROM handlers ORDER BY handler_id").fetchall()
    return [Handler(**dict(r)) for r in rows]


@app.get("/api/instructions", operation_id="get_instructions")
def get_instructions() -> Instructions:
    """Get the agent's instructions for running the queue and for working a claim."""
    return Instructions(
        queue=(INSTRUCTIONS / "queue.md").read_text(encoding="utf-8"),
        claim=(INSTRUCTIONS / "claim.md").read_text(encoding="utf-8"),
    )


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


def find_run(conn: sqlite3.Connection, run_id: int) -> Run:
    """Return a run with its to-do list, or raise 404."""
    row = conn.execute("SELECT * FROM runs WHERE run_id = ?", (run_id,)).fetchone()
    if row is None:
        raise HTTPException(404, f"No run {run_id}")
    return Run(**{**dict(row), "todos": json.loads(row["todos"])})


@app.post("/api/runs", operation_id="start_run")
def start_run(new: NewRun, conn: Conn) -> Run:
    """Start a run of the queue, capped at a number of claims."""
    cursor = conn.execute(
        "INSERT INTO runs (cap, todos, started_at) VALUES (?, '[]', ?)",
        (new.cap, db.now()),
    )
    return find_run(conn, cursor.lastrowid or 0)


@app.get("/api/runs/latest", operation_id="get_latest_run")
def get_latest_run(conn: Conn) -> Run | None:
    """Get the newest run with its to-do list, or nothing before the first run."""
    row = conn.execute("SELECT MAX(run_id) AS run_id FROM runs").fetchone()
    return None if row["run_id"] is None else find_run(conn, row["run_id"])


@app.put("/api/runs/{run_id}/todos", operation_id="update_todos")
def update_todos(run_id: int, todos: Todos, conn: Conn) -> Run:
    """Replace a run's to-do list with the whole list as it now stands."""
    find_run(conn, run_id)
    payload = json.dumps([t.model_dump() for t in todos.todos])
    conn.execute("UPDATE runs SET todos = ? WHERE run_id = ?", (payload, run_id))
    return find_run(conn, run_id)


@app.post("/api/runs/{run_id}/finish", operation_id="finish_run")
def finish_run(run_id: int, summary: Summary, conn: Conn) -> Run:
    """Finish a run with its summary for the handlers."""
    if find_run(conn, run_id).finished_at is not None:
        raise HTTPException(409, f"Run {run_id} has already finished")
    conn.execute(
        "UPDATE runs SET summary = ?, finished_at = ? WHERE run_id = ?",
        (summary.summary, db.now(), run_id),
    )
    return find_run(conn, run_id)


def require_status(row: sqlite3.Row, *allowed: str) -> None:
    """Raise 409 unless the claim is in one of the allowed states."""
    if row["status"] not in allowed:
        raise HTTPException(409, f"Claim {row['claim_id']} is {row['status']}")


def pay(
    conn: sqlite3.Connection, claim_id: str, amount: float, handler: str | None
) -> None:
    """Record the payment and mark the claim decided."""
    when = db.now()
    conn.execute(
        "INSERT INTO payments VALUES (?, ?, ?, ?, ?)",
        (claim_id, amount, handler, when if handler else None, when),
    )
    conn.execute(
        "UPDATE claims SET status = 'decided', decided_at = ? WHERE claim_id = ?",
        (when, claim_id),
    )


@app.post("/api/claims/{claim_id}/start", operation_id="start_claim")
def start_claim(claim_id: str, conn: Conn) -> ClaimDetail:
    """Start work on a waiting claim, which puts it in progress."""
    require_status(find_claim(conn, claim_id), "waiting")
    conn.execute(
        "UPDATE claims SET status = 'in_progress' WHERE claim_id = ?", (claim_id,)
    )
    return claim_detail(conn, claim_id)


def release_to(row: sqlite3.Row) -> tuple[str, str]:
    """Say where a claim in progress goes when work on it fails, and why."""
    if row["decision"] == "approve":
        return "awaiting_sign_off", "Left for a handler to check and pay"
    if row["attempts"] + 1 >= TRIES:
        return "needs_handler", f"Left for a handler after {TRIES} tries"
    return "waiting", "Put back in the queue to try again"


@app.post("/api/claims/{claim_id}/release", operation_id="release_claim")
def release_claim(claim_id: str, release: Release, conn: Conn) -> ClaimDetail:
    """Release a claim whose work failed: back to the queue, or left for a handler."""
    row = find_claim(conn, claim_id)
    require_status(row, "in_progress")
    status, outcome = release_to(row)
    conn.execute(
        "UPDATE claims SET status = ?, attempts = attempts + 1 WHERE claim_id = ?",
        (status, claim_id),
    )
    conn.execute(
        "INSERT INTO steps (claim_id, kind, text, at) VALUES (?, 'message', ?, ?)",
        (claim_id, f"{outcome}. What went wrong: {release.reason}", db.now()),
    )
    return claim_detail(conn, claim_id)


@app.post("/api/claims/{claim_id}/steps", operation_id="add_step")
def add_step(claim_id: str, step: NewStep, conn: Conn) -> Step:
    """Add a step the agent took on a claim it has started."""
    row = find_claim(conn, claim_id)
    require_status(row, "in_progress", "awaiting_sign_off", "decided")
    recorded = Step(kind=step.kind, text=step.text, at=db.now())
    conn.execute(
        "INSERT INTO steps (claim_id, kind, text, at) VALUES (?, ?, ?, ?)",
        (claim_id, recorded.kind, recorded.text, recorded.at),
    )
    return recorded


@app.post("/api/claims/{claim_id}/decision", operation_id="record_decision")
def record_decision(claim_id: str, new: NewDecision, conn: Conn) -> ClaimDetail:
    """Record the decision on a claim in progress: approve, decline or refer."""
    row = find_claim(conn, claim_id)
    require_status(row, "in_progress")
    if row["decision"] is not None:
        raise HTTPException(409, f"Claim {claim_id} already has a decision")
    payout = round(new.payout, 2)
    if new.decision != "approve" and payout != 0:
        raise HTTPException(422, f"A {new.decision} has a payout of $0")
    status, decided_at = "in_progress", None
    if new.decision != "approve":
        status, decided_at = "decided", db.now()
    elif payout > PAYOUT_LIMIT:
        status = "awaiting_sign_off"
    conn.execute(
        "UPDATE claims SET status = ?, decision = ?, payout = ?, reason = ?,"
        " policy_section = ?, decided_at = ? WHERE claim_id = ?",
        (
            status,
            new.decision,
            payout,
            new.reason,
            new.policy_section,
            decided_at,
            claim_id,
        ),
    )
    return claim_detail(conn, claim_id)


@app.post("/api/claims/{claim_id}/payment", operation_id="pay_claim")
def pay_claim(claim_id: str, payment: NewPayment, conn: Conn) -> ClaimDetail:
    """Pay an approved claim its payout; over the limit, only a sign-off pays."""
    row = find_claim(conn, claim_id)
    amount = round(payment.amount, 2)
    if amount > PAYOUT_LIMIT or row["status"] == "awaiting_sign_off":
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
    pay(conn, claim_id, amount, None)
    return claim_detail(conn, claim_id)


@app.post("/api/claims/{claim_id}/sign-off", operation_id="sign_off_claim")
def sign_off_claim(claim_id: str, sign_off: SignOff, conn: Conn) -> ClaimDetail:
    """Sign off a payout over the limit as a handler, which pays it."""
    row = find_claim(conn, claim_id)
    require_status(row, "awaiting_sign_off")
    handler = conn.execute(
        "SELECT * FROM handlers WHERE handler_id = ?", (sign_off.handler_id,)
    ).fetchone()
    if handler is None:
        raise HTTPException(404, f"No handler {sign_off.handler_id}")
    if not handler["can_approve_over_limit"]:
        raise HTTPException(403, f"{handler['name']} can't sign off over the limit")
    pay(conn, claim_id, row["payout"], sign_off.handler_id)
    return claim_detail(conn, claim_id)
