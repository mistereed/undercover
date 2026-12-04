"""Work the queue from the command line."""

from typing import Any
from uuid import uuid4

from agent import main


def line(claim: dict[str, Any]) -> str:
    """Sum up where a claim stands in one line."""
    decision = claim["decision"]
    if decision is None:
        return f"{claim['claim_id']}  no decision recorded  {claim['status']}"
    payout = f"${decision['payout']:,.2f}"
    return f"{claim['claim_id']}  {decision['decision']}  {payout}  {claim['status']}"


def waiting() -> list[str]:
    """Return the ids of the waiting claims, in queue order."""
    with main.backend() as client:
        claims = client.get("/api/claims").json()
    return [c["claim_id"] for c in claims if c["status"] == "waiting"]


def work(claim_id: str) -> str:
    """Work one claim if it's waiting, and sum up the result."""
    with main.backend() as client:
        response = client.get(f"/api/claims/{claim_id}")
    if response.is_error:
        return f"{claim_id}  {response.json()['detail']}"
    if response.json()["status"] != "waiting":
        return f"{claim_id}  skipped, already {response.json()['status']}"
    main.run(claim_id, f"{claim_id}-{uuid4().hex[:8]}")
    with main.backend() as client:
        return line(client.get(f"/api/claims/{claim_id}").json())


def work_queue(claim_ids: list[str]) -> None:
    """Work the claims named, or every waiting claim in queue order."""
    for claim_id in claim_ids or waiting():
        print(work(claim_id), flush=True)
