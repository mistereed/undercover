"""The harness: runs the claim agent on one claim and settles what happened.

`work_claim` is the one function the dispatcher calls. It carries a claim in progress
on from its thread's last step, or starts a waiting claim in a new thread, and each
claim graph runs in a context of its own, apart from the dispatcher's graph. For an
evaluation's copy, an approval held for sign-off counts as finished: nobody signs a
copy off, so once its work ends, its thread's saved progress is cleared.
"""

import contextvars
from collections.abc import Callable
from typing import Any
from uuid import uuid4

from langchain_core.language_models import BaseChatModel

from agent import graph, main, tools
from agent.graph import WAIT_AND_CARRY_ON
from agent.main import Configuration

REASON_LENGTH = 300

ClaimModel = Callable[[str], BaseChatModel | None]


def line(claim: dict[str, Any]) -> str:
    """Sum up where a claim stands in one line."""
    decision = claim["decision"]
    if decision is None:
        return f"{claim['claim_id']}  no decision recorded  {claim['status']}"
    payout = f"${decision['payout']:,.2f}"
    return f"{claim['claim_id']}  {decision['decision']}  {payout}  {claim['status']}"


def get_claim(claim_id: str) -> dict[str, Any]:
    """Return a claim from the backend."""
    with tools.backend() as client:
        response = client.get(f"/api/claims/{claim_id}")
    response.raise_for_status()
    return response.json()


RELEASED = {
    "waiting": "put back in the queue to try again",
    "needs_handler": "left for a handler",
    "awaiting_sign_off": "left for a handler to check and sign off",
}


def release(claim_id: str, reason: str) -> str:
    """Release a claim whose work failed, and say where it went in one line."""
    with tools.backend() as client:
        response = client.post(
            f"/api/claims/{claim_id}/release", json={"reason": reason}
        )
    if response.is_error:
        return f"{line(get_claim(claim_id))}  ({reason})"
    status = response.json()["status"]
    return f"{claim_id}  {RELEASED[status]}: {reason}"


def settle(claim_id: str, work: Callable[[], str | None]) -> str:
    """Do some work on a claim and sum it up; release the claim if the work fails or
    ends without a decision. A rate limit or a timeout isn't settled here: the claim
    stays in progress for the dispatcher to carry on after a wait. A stop such as
    Ctrl-C isn't a failure either. Work that finds nothing to do (None) leaves the
    claim as it is."""
    try:
        done = work()
    except WAIT_AND_CARRY_ON:
        raise
    except Exception as error:  # noqa: BLE001 - any other failure releases the claim
        reason = f"{type(error).__name__}: {error}"[:REASON_LENGTH]
        return release(claim_id, reason)
    claim = get_claim(claim_id)
    if done is None:
        return line(claim)
    if claim["status"] == "in_progress" and claim["decision"] is None:
        return release(claim_id, "The claim agent finished without a decision.")
    return line(claim)


def carry_on_one(
    claim_id: str,
    llm: BaseChatModel | None = None,
    *,
    run_id: int | None = None,
    built_from: Configuration | None = None,
    only_after_sign_off: bool = False,
) -> str:
    """Carry on with a claim in its own thread, from where it got to."""
    return settle(
        claim_id,
        lambda: contextvars.Context().run(
            main.carry_on,
            claim_id,
            llm,
            run_id=run_id,
            built_from=built_from,
            only_after_sign_off=only_after_sign_off,
        ),
    )


def start_one(
    claim_id: str,
    llm: BaseChatModel | None = None,
    *,
    run_id: int | None = None,
    built_from: Configuration | None = None,
) -> str:
    """Start a waiting claim with a fresh claim agent in a new thread."""
    thread_id = f"{claim_id}-{uuid4().hex[:8]}"
    return settle(
        claim_id,
        lambda: contextvars.Context().run(
            main.run, claim_id, thread_id, llm, run_id=run_id, built_from=built_from
        ),
    )


def clear_progress(claim_id: str) -> None:
    """Delete the saved progress of a copy's thread, so nothing of it is left to
    carry on."""
    thread_id = get_claim(claim_id)["thread_id"]
    if thread_id is not None:
        graph.checkpointer().delete_thread(thread_id)


def work_claim(
    claim_id: str,
    run_id: int | None,
    llm: BaseChatModel | None = None,
    built_from: Configuration | None = None,
) -> str:
    """Work one claim in a run, or in none, with a claim agent built from the run's
    version or the current one: carry it on if it's in progress, start it if it's
    waiting, and sum it up in one line. A rate limit or a timeout passes up
    to the dispatcher, with the claim's progress kept for it to carry on."""
    claim = get_claim(claim_id)
    if claim["status"] == "in_progress":
        result = carry_on_one(claim_id, llm, run_id=run_id, built_from=built_from)
    elif claim["status"] == "waiting":
        result = start_one(claim_id, llm, run_id=run_id, built_from=built_from)
    else:
        return f"{claim_id}  skipped, already {claim['status']}"
    if claim["evaluation_id"] is not None:
        clear_progress(claim_id)
    return result
