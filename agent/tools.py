"""The claim agent's tools: each reaches the backend's API, and nothing else."""

import json
from typing import Literal

import httpx
from langchain_core.tools import tool
from pydantic import BaseModel, Field

BACKEND_URL = "http://localhost:8000"


def backend() -> httpx.Client:
    """Return a client for the UnderCover backend."""
    return httpx.Client(base_url=BACKEND_URL, timeout=30)


def refusal(response: httpx.Response) -> str:
    """Say why the backend refused a request, for the model to read."""
    return f"Refused ({response.status_code}): {response.json()['detail']}"


def fetch(path: str) -> str:
    """GET a record from the backend and return it as JSON text."""
    with backend() as client:
        response = client.get(path)
    return refusal(response) if response.is_error else response.text


@tool
def get_claim(claim_id: str) -> str:
    """Get a claim: the customer's story, the items claimed and the documents."""
    with backend() as client:
        response = client.get(f"/api/claims/{claim_id}")
    if response.is_error:
        return refusal(response)
    return json.dumps(response.json()["claim"])


@tool
def get_policy(policy_id: str) -> str:
    """Get a policy: the plan, add-ons, purchase date, trip dates and travelers."""
    return fetch(f"/api/policies/{policy_id}")


@tool
def get_customer(customer_id: str) -> str:
    """Get a customer, with their earlier claims."""
    return fetch(f"/api/customers/{customer_id}")


@tool
def list_sections(document: str) -> str:
    """List the numbered sections of a document: policy_wording or claims_manual."""
    return fetch(f"/api/documents/{document}/sections")


@tool
def read_section(document: str, section: int) -> str:
    """Read one numbered section of a document: policy_wording or claims_manual."""
    with backend() as client:
        response = client.get(f"/api/documents/{document}/sections/{section}")
    return refusal(response) if response.is_error else response.json()["text"]


Benefit = Literal[
    "trip_cancellation",
    "trip_interruption",
    "trip_delay",
    "baggage_delay",
    "baggage",
    "passport",
    "emergency_medical",
]


class Line(BaseModel):
    """One covered item or expense on a claim."""

    description: str = Field(description="What the item or expense is")
    amount: float = Field(
        description="The total claimed for the line in US dollars, before any limits."
        " For several items, the total for all of them"
    )
    quantity: int = Field(
        default=1,
        ge=1,
        description="How many separate items the line holds, such as 3 for three"
        " shirts. A pair or a set is one item",
    )
    kind: Literal[
        "item", "electronics", "cash", "expense", "hotel", "meals_without_receipts"
    ] = Field(
        description=(
            "item: a belonging, or a pair or set that counts as one item. "
            "electronics: only a phone, tablet, laptop, camera or its lens, e-reader"
            " or smartwatch; any other device is an item. "
            "cash: cash that was lost or stolen. "
            "expense: any other cost with a receipt, such as a medical bill, a meal,"
            " a taxi, a fee or a prepaid trip cost. "
            "hotel: a hotel during a trip delay. "
            "meals_without_receipts: meals during a trip delay with no receipts."
        )
    )
    nights: int = Field(default=0, description="For a hotel, the number of nights")
    hours: float = Field(
        default=0,
        description="For meals without receipts, the length of the delay in hours",
    )


@tool(parse_docstring=True)
def calculate_payout(
    policy_id: str, benefit: Benefit, lines: list[Line], paid_by_others: float = 0.0
) -> str:
    """Work out the payout on an approved claim with UnderCover's payout rules.

    Args:
        policy_id: The customer's policy id
        benefit: The benefit the claim is paid under
        lines: The covered items and expenses, one for each line of the claim, with
            any excluded ones left out. A pair or a set counts as one item
        paid_by_others: Anything a carrier, hotel or other party has paid or
            refunded for the same loss
    """
    body = {
        "benefit": benefit,
        "lines": [line.model_dump() for line in lines],
        "paid_by_others": paid_by_others,
    }
    with backend() as client:
        response = client.post(f"/api/policies/{policy_id}/payout", json=body)
    return refusal(response) if response.is_error else response.text


@tool
def record_decision(
    claim_id: str, decision: str, payout: float, reason: str, policy_section: str
) -> str:
    """Record the decision: approve, decline or refer, with the payout in US dollars
    ($0 for a decline or a referral), the reason in two or three sentences and the
    policy section it rests on."""
    body = {
        "decision": decision,
        "payout": payout,
        "reason": reason,
        "policy_section": policy_section,
    }
    with backend() as client:
        response = client.post(f"/api/claims/{claim_id}/decision", json=body)
    if response.is_error:
        return refusal(response)
    return f"Recorded. The claim is now {response.json()['status']}."


TOOLS = [
    get_claim,
    get_policy,
    get_customer,
    list_sections,
    read_section,
    calculate_payout,
    record_decision,
]
