"""The UnderCover backend."""

import json
import sqlite3
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Any

from fastapi import Depends, FastAPI, HTTPException
from pydantic import BaseModel

from backend import db
from backend.records import policy_wording
from backend.seed import seed_if_missing

INSTRUCTIONS = Path(__file__).parent / "instructions.md"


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
def get_instructions() -> Document:
    """Get the UnderCover Agent's instructions."""
    return Document(text=INSTRUCTIONS.read_text(encoding="utf-8"))
