"""The queue agent: plans a run of the queue, hands each claim to a fresh claim agent,
keeps the to-do list the team watches, and writes the summary for the handlers."""

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Literal, get_args
from uuid import uuid4

from langchain.agents import AgentState, create_agent
from langchain.agents.middleware import AgentMiddleware, hook_config
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, HumanMessage
from langchain_core.tools import BaseTool, tool
from langgraph.runtime import Runtime
from pydantic import BaseModel

from agent import main, tools

REASON_LENGTH = 300
NUDGES = 2

ClaimModel = Callable[[str], BaseChatModel | None]


TodoStatus = Literal["to_do", "in_progress", "done", "left_for_handler"]


class TodoItem(BaseModel):
    text: str
    status: TodoStatus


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


def waiting_claims() -> list[dict[str, Any]]:
    """Return the waiting claims, in queue order."""
    with tools.backend() as client:
        claims = client.get("/api/claims").json()
    return [c for c in claims if c["status"] == "waiting"]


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
    ends without a decision. A stop such as Ctrl-C isn't a failure: the claim stays
    in progress, and the next run carries on from its last step. Work that finds
    nothing to do (None) leaves the claim as it is."""
    try:
        done = work()
    except Exception as error:  # noqa: BLE001 - any failure releases the claim
        reason = f"{type(error).__name__}: {error}"[:REASON_LENGTH]
        return release(claim_id, reason)
    claim = get_claim(claim_id)
    if done is None:
        return line(claim)
    if claim["status"] == "in_progress" and claim["decision"] is None:
        return release(claim_id, "The claim agent finished without a decision.")
    return line(claim)


def work_one(
    claim_id: str, llm: BaseChatModel | None = None, run_id: int | None = None
) -> str:
    """Work one waiting claim with a fresh claim agent in a new thread."""
    thread_id = f"{claim_id}-{uuid4().hex[:8]}"
    return settle(claim_id, lambda: main.run(claim_id, thread_id, llm, run_id=run_id))


def carry_on_one(
    claim_id: str,
    llm: BaseChatModel | None = None,
    *,
    only_after_sign_off: bool = False,
) -> str:
    """Carry on with a claim in its own thread, from where it got to."""
    return settle(
        claim_id,
        lambda: main.carry_on(claim_id, llm, only_after_sign_off=only_after_sign_off),
    )


def carry_on_stopped(claim_model: ClaimModel = lambda _: None) -> list[str]:
    """Carry on with every claim left in progress: stopped partway, or signed off
    while the agent was away."""
    with tools.backend() as client:
        claims = client.get("/api/claims").json()
    stopped = [c["claim_id"] for c in claims if c["status"] == "in_progress"]
    return [carry_on_one(c, claim_model(c)) for c in stopped]


def finish_stopped_run() -> str | None:
    """Finish the latest queue run if it was stopped before its summary."""
    with tools.backend() as client:
        latest = client.get("/api/runs/latest").json()
        if latest is None or latest["finished_at"] is not None:
            return None
        summary = (
            "This run was stopped before it finished."
            " The next run carried on with its claims and the rest of the queue."
        )
        client.post(
            f"/api/runs/{latest['run_id']}/finish", json={"summary": summary}
        ).raise_for_status()
    return f"Finished run {latest['run_id']}, which was stopped."


@dataclass
class QueueRun:
    """One run of the queue: its record in the backend, its cap and its claims."""

    run_id: int
    cap: int
    claim_model: ClaimModel = lambda _: None
    started: set[str] = field(default_factory=set)

    def room(self) -> int:
        """Return how many more new claims this run may start."""
        return self.cap - len(self.started)

    def missed(self) -> list[str]:
        """Return the waiting claims this run should still work."""
        waiting = [c["claim_id"] for c in waiting_claims()]
        retries = [c for c in waiting if c in self.started]
        fresh = [c for c in waiting if c not in self.started][: self.room()]
        return retries + fresh


def queue_tools(run: QueueRun) -> list[BaseTool]:
    """Build the queue agent's tools for one run."""

    @tool
    def list_waiting_claims() -> str:
        """List the waiting claims, and how many more the run may start."""
        rows = []
        for c in waiting_claims():
            again = ", put back to try again" if c["claim_id"] in run.started else ""
            rows.append(
                f"{c['claim_id']}  {c['customer_name']}, "
                f"{c['claim_type'].replace('_', ' ')}, submitted {c['submitted_on']}, "
                f"${c['amount_claimed']:,.2f}{again}"
            )
        rows.append(
            f"This run may start {run.room()} more new claims."
            " Claims put back to try again don't count."
        )
        return "\n".join(rows)

    @tool
    def work_claim(claim_id: str) -> str:
        """Hand a waiting claim to a fresh claim agent, and get back one line on it."""
        with tools.backend() as client:
            response = client.get(f"/api/claims/{claim_id}")
        if response.is_error:
            return tools.refusal(response)
        status = response.json()["status"]
        if status != "waiting":
            return f"Refused: {claim_id} is {status}, not waiting."
        if claim_id not in run.started and run.room() <= 0:
            return (
                f"Refused: this run has started its {run.cap} claims."
                f" {claim_id} stays waiting."
            )
        run.started.add(claim_id)
        result = work_one(claim_id, run.claim_model(claim_id), run.run_id)
        print(result, flush=True)
        return result

    @tool
    def write_todos(todos: list[TodoItem]) -> str:
        """Replace the run's to-do list with the whole list as it now stands. Each
        item has its text and a status: to_do, in_progress, done or left_for_handler."""
        items = [t.model_dump() for t in todos]
        with tools.backend() as client:
            client.put(
                f"/api/runs/{run.run_id}/todos", json={"todos": items}
            ).raise_for_status()
        counts = [
            f"{sum(t.status == s for t in todos)} {s}" for s in get_args(TodoStatus)
        ]
        return "To-do list saved: " + ", ".join(counts)

    return [list_waiting_claims, work_claim, write_todos]


class MissedClaims(AgentMiddleware[AgentState[Any], Any]):
    """Before the queue agent finishes, send it back to any waiting claim it missed."""

    def __init__(self, run: QueueRun) -> None:
        super().__init__()
        self.run = run
        self.nudges = 0

    @hook_config(can_jump_to=["model"])
    def after_model(
        self, state: AgentState[Any], runtime: Runtime[Any]
    ) -> dict[str, Any] | None:
        """When the agent tries to finish, check the queue for claims it missed."""
        last = state["messages"][-1]
        if not isinstance(last, AIMessage) or last.tool_calls:
            return None
        if self.nudges >= NUDGES:
            return None
        missed = self.run.missed()
        if not missed:
            return None
        self.nudges += 1
        note = (
            f"Before you finish: {', '.join(missed)} still waiting within this run's"
            " limit. Work them, update the to-do list, then finish with the summary."
        )
        return {"messages": [HumanMessage(content=note)], "jump_to": "model"}


def run_queue(
    cap: int,
    llm: BaseChatModel | None = None,
    claim_model: ClaimModel = lambda _: None,
) -> str:
    """Run the queue, capped at a number of claims, and return the summary."""
    with tools.backend() as client:
        instructions = client.get("/api/instructions").json()["queue"]
        response = client.post("/api/runs", json={"cap": cap})
    response.raise_for_status()
    run = QueueRun(response.json()["run_id"], cap, claim_model)
    agent = create_agent(
        llm or main.model(),
        tools=queue_tools(run),
        system_prompt=instructions,
        middleware=[main.retries(), MissedClaims(run)],
    )
    request = f"Run the queue. This run may start up to {cap} claims."
    try:
        result: Any = agent.invoke(
            {"messages": [HumanMessage(content=request)]},
            config=main.tracing(f"run-{run.run_id}"),
        )
        summary = str(result["messages"][-1].text) or "The run finished."
    except Exception as error:  # noqa: BLE001 - the run still gets a summary
        summary = f"The run stopped early: {type(error).__name__}: {error}"
    with tools.backend() as client:
        client.post(
            f"/api/runs/{run.run_id}/finish", json={"summary": summary}
        ).raise_for_status()
    return summary
