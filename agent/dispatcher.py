"""The dispatcher: works the claims with up to N claim agents at once, in the style of
labs/week2day4.ipynb, for a dispatch of the queue or an evaluation of a labelled set's
copies. A LangGraph graph with no model and no checkpointer:

START → list_claims ──a Send for each claim──→ work_claim, up to N at once
      → finish_run → END

Each claim saves its own progress in its own thread, so the dispatcher saves none, and
the next dispatch finishes whatever a stopped one left in progress.
"""

import operator
from collections.abc import Callable, Collection
from typing import Annotated, Any, Literal, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from langgraph.types import Command, RetryPolicy, Send

from agent import harness, main, tools
from agent.graph import WAIT_AND_CARRY_ON
from agent.harness import ClaimModel
from agent.main import Run

TRIES = 3
ATTEMPTS = 2
RETRY_DELAY = 5.0


class Task(TypedDict):
    """One claim for one claim agent, in its run."""

    claim_id: str
    run: Run


class Dispatch(TypedDict):
    """What the dispatcher keeps for one dispatch or evaluation. An evaluation names
    its labelled set, whether it's the tiny five, and the improver's round it's part
    of, if any; a dispatch has no set."""

    n: int
    eval_set: str | None
    tiny: bool
    round_id: int | None
    run: Run
    claims: list[str]
    results: Annotated[list[str], operator.add]
    status: str


def always() -> bool:
    """Outside a round, nothing stops a claim from starting."""
    return True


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
        Send("work_claim", Task(claim_id=claim_id, run=state["run"]))
        for claim_id in state["claims"]
    ]


def leave_in_progress(state: Task) -> Command[Literal["finish_run"]]:
    """When a claim is still hitting rate limits or timeouts after its waits, leave
    it in progress for the next dispatch, and let the dispatch go on."""
    note = "still in progress after repeated rate limits or timeouts"
    line = f"{state['claim_id']}  {note}; the next dispatch carries it on"
    return Command(update={"results": [line]}, goto="finish_run")


def finish_run(state: Dispatch) -> dict[str, Any]:
    """Mark the dispatch finished once every claim agent has finished. The backend
    marks it stopped instead when its round cut it short."""
    with tools.backend() as client:
        response = client.post(f"/api/runs/{state['run']['run_id']}/finish")
    response.raise_for_status()
    return {"status": response.json()["status"]}


def build_dispatcher(
    claim_model: ClaimModel, resuming: Collection[str], may_start: Callable[[], bool]
) -> CompiledStateGraph[Any, Any, Any, Any]:
    """Build the dispatcher's graph, with a model for each claim (None for the
    default), the claims the service is resuming, and a check made before each claim
    that its round still lets one start."""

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
            run.update(
                eval_set=state["eval_set"],
                tiny=state["tiny"],
                round_id=state["round_id"],
            )
        with tools.backend() as client:
            response = client.post(path, json=run)
        response.raise_for_status()
        opened = response.json()
        return {
            "run": Run(
                run_id=opened["run_id"],
                round_id=opened["round_id"],
                built_from=main.configuration(opened["config_version"]),
            ),
            "claims": opened["claim_ids"],
        }

    def work_claim(state: Task) -> dict[str, Any]:
        """Work one claim through the harness; a claim put back in the queue after an
        error is tried once more."""
        claim_id, run = state["claim_id"], state["run"]
        result = f"{claim_id}  not started: its round stopped or spent its limit"
        for _ in range(ATTEMPTS):
            if not may_start():
                break
            result = harness.work_claim(claim_id, run, claim_model(claim_id))
            if harness.get_claim(claim_id)["status"] != "waiting":
                break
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
    dispatcher = build_dispatcher(claim_model, resuming, always)
    start = {
        "n": n,
        "eval_set": None,
        "tiny": False,
        "round_id": None,
        "results": [],
    }
    return dispatcher.invoke(start, {"max_concurrency": n})["results"]


def evaluate(
    eval_set: str,
    tiny: bool,
    n: int,
    claim_model: ClaimModel = lambda _: None,
) -> list[str]:
    """Work copies of a labelled set's claims, or of its tiny five, with up to n claim
    agents at once, and return a line on each. The backend scores them."""
    dispatcher = build_dispatcher(claim_model, (), always)
    start = {
        "n": n,
        "eval_set": eval_set,
        "tiny": tiny,
        "round_id": None,
        "results": [],
    }
    return dispatcher.invoke(start, {"max_concurrency": n})["results"]


def evaluate_in_round(
    round_id: int,
    eval_set: str,
    n: int,
    claim_model: ClaimModel,
    may_start: Callable[[], bool],
) -> bool:
    """Work copies of a whole labelled set for one of the improver's rounds, on the
    version the round is at, and say whether every claim was worked."""
    dispatcher = build_dispatcher(claim_model, (), may_start)
    start = {
        "n": n,
        "eval_set": eval_set,
        "tiny": False,
        "round_id": round_id,
        "results": [],
    }
    done = dispatcher.invoke(start, {"max_concurrency": n})
    for line in done["results"]:
        print(line, flush=True)
    return done["status"] == "finished"
