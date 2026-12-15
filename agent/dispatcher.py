"""The dispatcher: works the claims with up to N claim agents at once, in the style of
labs/week2day4.ipynb. A LangGraph graph with no model and no checkpointer:

START → list_claims ──a Send for each claim──→ work_claim, up to N at once
      → finish_run → END

Each claim saves its own progress in its own thread, so the dispatcher saves none, and
the next dispatch finishes whatever a stopped one left in progress.
"""

import operator
from collections.abc import Collection
from typing import Annotated, Any, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from langgraph.types import RetryPolicy, Send

from agent import harness, main, tools
from agent.graph import WAIT_AND_CARRY_ON
from agent.harness import ClaimModel

TRIES = 3
RETRY_DELAY = 5.0


class Task(TypedDict):
    """One claim for one claim agent, in its run."""

    claim_id: str
    run_id: int


class Dispatch(TypedDict):
    """What the dispatcher keeps for one dispatch."""

    n: int
    run_id: int
    claims: list[str]
    results: Annotated[list[str], operator.add]


def claims_to_work(resuming: Collection[str]) -> list[str]:
    """Every claim in progress, then every waiting claim, oldest submitted first,
    leaving out any claim the agent's service is resuming after a sign-off."""
    with tools.backend() as client:
        claims = client.get("/api/claims").json()
    to_work = [
        c
        for c in claims
        if c["status"] in ("in_progress", "waiting") and c["claim_id"] not in resuming
    ]
    to_work.sort(key=lambda c: (c["status"] != "in_progress", c["submitted_on"]))
    return [c["claim_id"] for c in to_work]


def fan_out(state: Dispatch) -> list[Send] | str:
    """Send each claim to a claim agent, or finish when there are none."""
    if not state["claims"]:
        return "finish_run"
    return [
        Send("work_claim", Task(claim_id=claim_id, run_id=state["run_id"]))
        for claim_id in state["claims"]
    ]


def leave_in_progress(state: Task) -> dict[str, Any]:
    """When a claim is still hitting rate limits or timeouts after its waits, leave
    it in progress for the next dispatch, and let the dispatch go on."""
    note = "still in progress after repeated rate limits or timeouts"
    return {
        "results": [f"{state['claim_id']}  {note}; the next dispatch carries it on"]
    }


def finish_run(state: Dispatch) -> dict[str, Any]:
    """Mark the dispatch finished once every claim agent has finished."""
    with tools.backend() as client:
        client.post(f"/api/runs/{state['run_id']}/finish").raise_for_status()
    return {}


def build_dispatcher(
    claim_model: ClaimModel, resuming: Collection[str]
) -> CompiledStateGraph[Any, Any, Any, Any]:
    """Build the dispatcher's graph, with a model for each claim (None for the
    default) and the claims the service is resuming."""

    def list_claims(state: Dispatch) -> dict[str, Any]:
        """Choose the claims to work and record the dispatch in the backend."""
        claim_ids = claims_to_work(resuming)
        with tools.backend() as client:
            response = client.post(
                "/api/runs/dispatches",
                json={
                    "n": state["n"],
                    "model": main.model_name(),
                    "reasoning_effort": main.reasoning_effort(),
                    "claim_ids": claim_ids,
                },
            )
        response.raise_for_status()
        return {"run_id": response.json()["run_id"], "claims": claim_ids}

    def work_claim(state: Task) -> dict[str, Any]:
        """Work one claim through the harness; a claim put back in the queue after an
        error is tried once more."""
        claim_id, run_id = state["claim_id"], state["run_id"]
        result = harness.work_claim(claim_id, run_id, claim_model(claim_id))
        if harness.get_claim(claim_id)["status"] == "waiting":
            result = harness.work_claim(claim_id, run_id, claim_model(claim_id))
        return {"results": [result]}

    retries = RetryPolicy(
        max_attempts=TRIES,
        initial_interval=RETRY_DELAY,
        retry_on=WAIT_AND_CARRY_ON,
    )
    builder = StateGraph(Dispatch)
    builder.add_node("list_claims", list_claims)
    builder.add_node(
        "work_claim",
        work_claim,
        input_schema=Task,
        retry_policy=retries,
        error_handler=leave_in_progress,
    )
    builder.add_node("finish_run", finish_run)
    builder.add_edge(START, "list_claims")
    builder.add_conditional_edges("list_claims", fan_out, ["work_claim", "finish_run"])
    builder.add_edge("work_claim", "finish_run")
    builder.add_edge("finish_run", END)
    return builder.compile()


def dispatch(
    n: int,
    claim_model: ClaimModel = lambda _: None,
    resuming: Collection[str] = (),
) -> list[str]:
    """Work every claim in progress and every waiting claim with up to n claim agents
    at once, and return a line on each."""
    dispatcher = build_dispatcher(claim_model, resuming)
    result = dispatcher.invoke({"n": n, "results": []}, {"max_concurrency": n})
    return result["results"]
