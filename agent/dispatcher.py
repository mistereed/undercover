"""The dispatcher: works the claims with up to N claim agents at once, in the style of
labs/week2day4.ipynb, for a dispatch of the queue or an evaluation of a labelled set's
copies. A LangGraph graph with no model and no checkpointer:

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
from agent.main import Configuration

TRIES = 3
RETRY_DELAY = 5.0


class Task(TypedDict):
    """One claim for one claim agent, in its run, built from the run's version."""

    claim_id: str
    run_id: int
    built_from: Configuration


class Dispatch(TypedDict):
    """What the dispatcher keeps for one dispatch or evaluation. An evaluation names
    its labelled set, and whether it's the tiny five; a dispatch has no set."""

    n: int
    eval_set: str | None
    tiny: bool
    run_id: int
    built_from: Configuration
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
        Send(
            "work_claim",
            Task(
                claim_id=claim_id,
                run_id=state["run_id"],
                built_from=state["built_from"],
            ),
        )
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
        """Record the run in the backend with the claims it works: for a dispatch,
        the claims to work in the queue; for an evaluation, the copies the backend
        makes of the set. Its claim agents are built from the run's version."""
        run: dict[str, Any] = {"n": state["n"]}
        if state["eval_set"] is None:
            path = "/api/runs/dispatches"
            run["claim_ids"] = claims_to_work(resuming)
        else:
            path = "/api/runs/evaluations"
            run.update(eval_set=state["eval_set"], tiny=state["tiny"])
        with tools.backend() as client:
            response = client.post(path, json=run)
        response.raise_for_status()
        opened = response.json()
        return {
            "run_id": opened["run_id"],
            "claims": opened["claim_ids"],
            "built_from": main.configuration(opened["config_version"]),
        }

    def work_claim(state: Task) -> dict[str, Any]:
        """Work one claim through the harness; a claim put back in the queue after an
        error is tried once more."""
        claim_id, run_id = state["claim_id"], state["run_id"]
        built_from = state["built_from"]
        result = harness.work_claim(claim_id, run_id, claim_model(claim_id), built_from)
        if harness.get_claim(claim_id)["status"] == "waiting":
            result = harness.work_claim(
                claim_id, run_id, claim_model(claim_id), built_from
            )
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
    start = {"n": n, "eval_set": None, "tiny": False, "results": []}
    return dispatcher.invoke(start, {"max_concurrency": n})["results"]


def evaluate(
    eval_set: str,
    tiny: bool,
    n: int,
    claim_model: ClaimModel = lambda _: None,
) -> list[str]:
    """Work copies of a labelled set's claims, or of its tiny five, with up to n claim
    agents at once, and return a line on each. The backend scores them."""
    dispatcher = build_dispatcher(claim_model, ())
    start = {"n": n, "eval_set": eval_set, "tiny": tiny, "results": []}
    return dispatcher.invoke(start, {"max_concurrency": n})["results"]
