"""The claim agent as a LangGraph graph, in the style of labs/week2day3.ipynb.

START → agent ⇄ tools; when the model stops asking for tools → check, which asks the
backend where the claim stands → sign_off (waits for a handler with interrupt()) → pay,
or straight to pay, or END. The backend decides whether a payout needs a sign-off; the
graph never applies the limit itself.
"""

import os
from functools import cache
from typing import Annotated, Any, TypedDict

from langchain_core.exceptions import ModelRateLimitError, ModelTimeoutError
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AnyMessage, BaseMessage, SystemMessage
from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages
from langgraph.graph.state import CompiledStateGraph
from langgraph.prebuilt import ToolNode
from langgraph.types import RetryPolicy, interrupt
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from agent import tools

MODEL_CALL_LIMIT = 30
MODEL_RETRIES = 2
RETRY_DELAY = 1.0
POOL_SIZE = 4
POOL_WAIT_SECONDS = 300
SCHEMA = "undercover"


class ModelCallLimitError(RuntimeError):
    """The claim agent went round in circles."""


WAIT_AND_CARRY_ON = (ModelRateLimitError, ModelTimeoutError)


class ClaimState(TypedDict):
    """What the graph keeps for one claim."""

    messages: Annotated[list[AnyMessage], add_messages]
    claim_id: str
    model_calls: int
    status: str
    decision: str | None
    payout: float
    signed_off_by: str


def claim(claim_id: str) -> dict[str, Any]:
    """Read a claim from the backend."""
    with tools.backend() as client:
        response = client.get(f"/api/claims/{claim_id}")
    response.raise_for_status()
    return response.json()


def run_of(config: RunnableConfig) -> int | None:
    """Return the dispatch or evaluation a claim is being worked in, if any."""
    return config.get("configurable", {}).get("run")


def record_model_call(claim_id: str, run_id: int | None, reply: BaseMessage) -> None:
    """Record a model reply's tokens and cost, as OpenRouter reports them."""
    usage = getattr(reply, "usage_metadata", None) or {}
    cost = reply.response_metadata.get("token_usage", {}).get("cost") or 0.0
    with tools.backend() as client:
        client.post(
            f"/api/claims/{claim_id}/model-calls",
            json={
                "run_id": run_id,
                "input_tokens": usage.get("input_tokens", 0),
                "output_tokens": usage.get("output_tokens", 0),
                "cost": cost,
            },
        ).raise_for_status()


def retry_on(error: Exception) -> bool:
    """Retry a failed model call, but not one stopped by the call limit, nor a rate
    limit or a timeout, which the dispatcher waits out and carries on from."""
    return not isinstance(error, (ModelCallLimitError, *WAIT_AND_CARRY_ON))


def check(state: ClaimState) -> dict[str, Any]:
    """Ask the backend where the claim stands once the agent has finished."""
    record = claim(state["claim_id"])
    decision = record["decision"] or {}
    return {
        "status": record["status"],
        "decision": decision.get("decision"),
        "payout": decision.get("payout", 0.0),
    }


def sign_off(state: ClaimState) -> dict[str, Any]:
    """Wait for a handler's sign-off, unless one is already recorded."""
    record = claim(state["claim_id"])
    if record["sign_off"] is None:
        interrupt({"claim_id": state["claim_id"], "payout": state["payout"]})
        record = claim(state["claim_id"])
    return {"signed_off_by": (record["sign_off"] or {}).get("signed_off_by", "")}


def pay(state: ClaimState) -> dict[str, Any]:
    """Pay the approved payout; the backend counts a repeat as done."""
    with tools.backend() as client:
        client.post(
            f"/api/claims/{state['claim_id']}/payment",
            json={"amount": state["payout"]},
        ).raise_for_status()
    return {"status": "decided", "payout": state["payout"]}


def after_agent(state: ClaimState) -> str:
    """Run the tools the model asked for, or check where the claim stands."""
    last = state["messages"][-1]
    return "tools" if getattr(last, "tool_calls", None) else "check"


def after_check(state: ClaimState) -> str:
    """Wait for a sign-off when the backend says so, pay an approval, or end."""
    if state["status"] == "awaiting_sign_off":
        return "sign_off"
    if state["decision"] == "approve" and state["status"] == "in_progress":
        return "pay"
    return END


def build_graph(
    llm: BaseChatModel, saver: BaseCheckpointSaver[Any], instructions: str
) -> CompiledStateGraph[Any, Any, Any, Any]:
    """Build the claim agent's graph on a model, with its progress saved by a saver."""
    model_with_tools = llm.bind_tools(tools.TOOLS)
    system_message = SystemMessage(instructions)

    def agent(state: ClaimState, config: RunnableConfig) -> dict[str, Any]:
        """Call the model with the conversation so far, at most 30 times, and record
        the call's cost."""
        calls = state.get("model_calls", 0)
        if calls >= MODEL_CALL_LIMIT:
            raise ModelCallLimitError(f"Stopped after {MODEL_CALL_LIMIT} model calls")
        reply = model_with_tools.invoke([system_message, *state["messages"]])
        record_model_call(state["claim_id"], run_of(config), reply)
        return {"messages": [reply], "model_calls": calls + 1}

    retries = RetryPolicy(
        max_attempts=MODEL_RETRIES + 1,
        initial_interval=RETRY_DELAY,
        jitter=False,
        retry_on=retry_on,
    )
    builder = StateGraph(ClaimState)
    builder.add_node("agent", agent, retry_policy=retries)
    builder.add_node("tools", ToolNode(tools.TOOLS))
    builder.add_node("check", check)
    builder.add_node("sign_off", sign_off)
    builder.add_node("pay", pay)

    builder.add_edge(START, "agent")
    builder.add_conditional_edges("agent", after_agent, ["tools", "check"])
    builder.add_edge("tools", "agent")
    builder.add_conditional_edges("check", after_check, ["sign_off", "pay", END])
    builder.add_edge("sign_off", "pay")
    builder.add_edge("pay", END)

    return builder.compile(checkpointer=saver)


@cache
def connections() -> ConnectionPool[Any]:
    """Open this process's pool of connections to Supabase, in the undercover schema,
    with at most POOL_SIZE; a claim agent waits for a free one rather than fail. The
    checkpointer's tables are set up once."""
    pool = ConnectionPool(
        os.environ["DATABASE_URL"],
        min_size=1,
        max_size=POOL_SIZE,
        timeout=POOL_WAIT_SECONDS,
        kwargs={
            "autocommit": True,
            "prepare_threshold": 0,
            "row_factory": dict_row,
            "options": f"-c search_path={SCHEMA}",
        },
    )
    with pool.connection() as conn:
        conn.execute(f"CREATE SCHEMA IF NOT EXISTS {SCHEMA}")
    PostgresSaver(pool).setup()  # type: ignore[arg-type]
    return pool


@cache
def memory() -> InMemorySaver:
    """The saver for when there's no DATABASE_URL, as in the tests: one for the
    process, so a claim carries on from what it saved."""
    return InMemorySaver()


def checkpointer() -> BaseCheckpointSaver[Any]:
    """A saver of its own for each claim run, on the process's one pool. A saver
    holds a lock around every read and write, so one shared by 25 claim agents would
    make them take turns."""
    if not os.getenv("DATABASE_URL"):
        return memory()
    return PostgresSaver(connections())  # type: ignore[arg-type]
