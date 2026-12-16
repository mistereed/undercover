"""The backend's calls to the agent's service, at UNDERCOVER_AGENT or port 8002.

The backend writes nothing the service needs before it calls: the service records the
dispatch or evaluation itself once it starts.
"""

import os
from contextlib import suppress
from typing import Any

import httpx
from fastapi import HTTPException

AGENT_URL = "http://127.0.0.1:8002"
TIMEOUT = 20
NOT_RUNNING = "The agent's service isn't running. Start it with npm run dev."


def url() -> str:
    """Return the agent's service's address."""
    return os.getenv("UNDERCOVER_AGENT", AGENT_URL)


def tell_about_sign_off(claim_id: str) -> None:
    """Tell the agent's service a claim is signed off. If it can't be reached, the
    sign-off stands and the next dispatch carries the claim on."""
    with suppress(httpx.HTTPError):
        httpx.post(f"{url()}/claims/{claim_id}/resume", timeout=TIMEOUT)


def tell_about_stop(round_id: int, thread_id: str) -> None:
    """Tell the agent's service a round is stopped, with its thread to clear. If it
    can't be reached, the stop stands."""
    with suppress(httpx.HTTPError):
        httpx.post(
            f"{url()}/rounds/{round_id}/stop",
            json={"thread_id": thread_id},
            timeout=TIMEOUT,
        )


def start(path: str, body: dict[str, Any]) -> dict[str, Any]:
    """Ask the agent's service to start some work; pass on its refusal, or say it
    isn't running."""
    try:
        response = httpx.post(f"{url()}{path}", json=body, timeout=TIMEOUT)
    except httpx.TransportError as error:
        raise HTTPException(503, NOT_RUNNING) from error
    if response.is_error:
        raise HTTPException(response.status_code, response.json()["detail"])
    return response.json()


def start_dispatch(n: int) -> dict[str, Any]:
    """Ask the agent's service to start a dispatch with n claim agents at once."""
    return start("/dispatches", {"n": n})


def start_evaluation(eval_set: str, tiny: bool, n: int) -> dict[str, Any]:
    """Ask the agent's service to start an evaluation of a labelled set, or its tiny
    five, with n claim agents at once."""
    return start("/evaluations", {"eval_set": eval_set, "tiny": tiny, "n": n})


def start_round(handler_id: str) -> dict[str, Any]:
    """Ask the agent's service to start a round of the improver for a handler."""
    return start("/rounds", {"handler_id": handler_id})


def decide_proposal(round_id: int, answer: dict[str, Any]) -> dict[str, Any]:
    """Pass a handler's approval or rejection of a round's proposal to the agent's
    service."""
    return start(f"/rounds/{round_id}/decision", answer)
