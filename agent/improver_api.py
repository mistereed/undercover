"""The improver's client: the only part of the agent that calls the operations on a
round. The claim agent's client, in agent/tools.py, has no way to the scores or the
handlers' decisions."""

from typing import Any, TypedDict

import httpx

from agent import tools

ROUNDS = "/api/runs/rounds"
REFUSED = (400, 404, 422)
CLOSED = 409


class RefusedError(Exception):
    """The backend refused something, and says why."""

    def __init__(self, status: int, detail: str) -> None:
        super().__init__(detail)
        self.status = status
        self.detail = detail


class RoundClosedError(RefusedError):
    """The round has stopped or finished, so it takes no more work."""


class RoundWork(TypedDict):
    """What the backend says a round needs."""

    round_id: int
    thread_id: str
    recipe: str
    agents_at_once: int
    first_evaluations: list[str]


def answer(response: httpx.Response) -> Any:
    """Return the backend's answer, or raise its refusal."""
    if response.status_code == CLOSED or response.status_code in REFUSED:
        detail = str(response.json()["detail"])
        refusal = RoundClosedError if response.status_code == CLOSED else RefusedError
        raise refusal(response.status_code, detail)
    response.raise_for_status()
    return response.json()


def get(path: str) -> Any:
    """Read something about a round."""
    with tools.backend() as client:
        return answer(client.get(f"{ROUNDS}{path}"))


def post(path: str, body: dict[str, Any] | None = None) -> Any:
    """Record something about a round."""
    with tools.backend() as client:
        return answer(client.post(f"{ROUNDS}{path}", json=body or {}))


def open_round(thread_id: str, handler_id: str) -> RoundWork:
    """Record a round as it starts."""
    return post("", {"thread_id": thread_id, "handler_id": handler_id})


def get_round_work(round_id: int) -> RoundWork:
    """Read what an open round needs."""
    return get(f"/{round_id}")


def record_stage(round_id: int, stage: str, progress: int | None = None) -> None:
    """Record where a round has got to."""
    post(f"/{round_id}/stage", {"stage": stage, "progress": progress})


def record_proposal(round_id: int, proposal: dict[str, Any]) -> None:
    """Record a proposal as waiting for a handler."""
    post(f"/{round_id}/proposal", proposal)


def record_decision(
    round_id: int, handler_id: str, approved: bool, reason: str
) -> None:
    """Record a handler's approval or rejection of the proposal waiting."""
    post(
        f"/{round_id}/decisions",
        {"handler_id": handler_id, "approved": approved, "reason": reason},
    )


def may_go_on(round_id: int) -> bool:
    """Say whether a round is still open."""
    return get(f"/{round_id}/spending")["open"]


def may_start_claim(round_id: int) -> bool:
    """Say whether a round is open with some of its limit left, so another claim may
    start."""
    spending = get(f"/{round_id}/spending")
    return spending["open"] and spending["left"] > 0


def check_spending(round_id: int) -> dict[str, Any]:
    """Check that the new version's evaluations fit what's left of the limit."""
    return post(f"/{round_id}/evaluation-check")


def record_verdict(round_id: int) -> dict[str, Any]:
    """Have the backend keep the version the round evaluated, or roll it back."""
    return post(f"/{round_id}/verdict")


def record_call(
    round_id: int, input_tokens: int, output_tokens: int, cost: float
) -> None:
    """Record the tokens and cost of one of the improver's model calls."""
    post(
        f"/{round_id}/improver-calls",
        {"input_tokens": input_tokens, "output_tokens": output_tokens, "cost": cost},
    )


def finish_round(round_id: int, *, stopped: bool, note: str | None) -> None:
    """Record that a round has finished, or had to stop."""
    post(f"/{round_id}/finish", {"stopped": stopped, "note": note})


def read_results(round_id: int) -> dict[str, Any]:
    """Read the results the improver works from."""
    return get(f"/{round_id}/results")
