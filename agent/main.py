"""The claim agent: works one claim through its graph, recording each step on the claim.

`start` starts a waiting claim in a new thread. `carry_on` picks a claim up again from
its thread's last checkpoint: after a restart, or after a handler's sign-off.
"""

import json
import os
from datetime import UTC, datetime
from typing import Any, TypedDict

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, ToolMessage
from langchain_core.runnables import RunnableConfig
from langchain_openai import ChatOpenAI
from langfuse import get_client
from langfuse.langchain import CallbackHandler
from langgraph.graph.state import CompiledStateGraph
from langgraph.types import Command
from pydantic import SecretStr

from agent import graph, tools

OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"
MODEL_TIMEOUT = 120
RESULT_PREVIEW = 300

ClaimGraph = CompiledStateGraph[Any, Any, Any, Any]


class Configuration(TypedDict):
    """What a claim agent is built from: one version of our configuration."""

    version: int
    instructions: str
    model: str
    reasoning_effort: str


class Run(TypedDict):
    """The dispatch or evaluation a claim is worked in, the improver's round it's part
    of, if any, and the version its claim agents are built from."""

    run_id: int
    round_id: int | None
    built_from: Configuration


def configuration(version: int | None = None) -> Configuration:
    """Read a version of the claim agent's configuration, or the current one."""
    name = "current" if version is None else version
    with tools.backend() as client:
        response = client.get(f"/api/configurations/{name}/agent")
    response.raise_for_status()
    return response.json()


def model(built_from: Configuration) -> ChatOpenAI:
    """Return a version's model at its reasoning effort; at default, OpenRouter
    chooses the effort."""
    effort = built_from["reasoning_effort"]
    return ChatOpenAI(
        model=built_from["model"],
        base_url=OPENROUTER_BASE_URL,
        api_key=SecretStr(os.environ["OPENROUTER_API_KEY"]),
        reasoning_effort=None if effort == "default" else effort,
        timeout=MODEL_TIMEOUT,
    )


def tags(run: Run | None) -> list[str]:
    """Name a claim's run, and its round, so its trace can be found by either."""
    if run is None:
        return []
    round_id = run["round_id"]
    return [f"run-{run['run_id']}", *([f"round-{round_id}"] if round_id else [])]


def tracing(session_id: str, tagged: list[str]) -> RunnableConfig:
    """Return the run config that traces to Langfuse in one session, with its tags,
    when Langfuse's keys are set."""
    if not os.getenv("LANGFUSE_PUBLIC_KEY"):
        return RunnableConfig()
    metadata: dict[str, Any] = {"langfuse_session_id": session_id}
    if tagged:
        metadata["langfuse_tags"] = tagged
    return RunnableConfig(callbacks=[CallbackHandler()], metadata=metadata)


def flush_traces() -> None:
    """Send any traces still waiting to Langfuse."""
    if os.getenv("LANGFUSE_PUBLIC_KEY"):
        get_client().flush()


def steps(message: BaseMessage) -> list[tuple[str, str]]:
    """Turn one message from the agent's run into steps for the dashboard."""
    if isinstance(message, ToolMessage):
        text = str(message.text)
        if len(text) > RESULT_PREVIEW:
            text = text[:RESULT_PREVIEW] + "…"
        return [("tool_result", f"{message.name}: {text}")]
    if isinstance(message, AIMessage):
        found: list[tuple[str, str]] = []
        if message.text:
            found.append(("message", str(message.text)))
        for call in message.tool_calls:
            found.append(("tool_call", f"{call['name']} {json.dumps(call['args'])}"))
        return found
    return []


def node_steps(node: str, update: Any) -> list[tuple[str, str]]:
    """Turn one node's update into steps: the messages, the pause, the sign-off and
    the payment."""
    if node == "__interrupt__":
        payout = update[0].value["payout"]
        return [("message", f"Waiting for a handler to sign off ${payout:,.2f}.")]
    if node == "pay":
        return [("message", f"Paid ${update['payout']:,.2f}.")]
    return [s for m in (update or {}).get("messages", []) for s in steps(m)]


def claim_graph(llm: BaseChatModel | None, run: Run | None = None) -> ClaimGraph:
    """Build the claim graph from the version its run uses, or from the current one
    outside a run."""
    built_from = run["built_from"] if run else configuration()
    return graph.build_graph(
        llm or model(built_from), graph.checkpointer(), built_from["instructions"]
    )


def thread(thread_id: str, run: Run | None = None) -> RunnableConfig:
    """Return the config for one claim's thread, traced in its own session, with the
    dispatch or evaluation it's worked in."""
    config = tracing(thread_id, tags(run))
    run_id = run["run_id"] if run else None
    config["configurable"] = {"thread_id": thread_id, "run": run_id}
    return config


def record_work(claim_id: str, run: Run | None, started: datetime) -> None:
    """Record how long the agent has just worked on a claim."""
    seconds = (datetime.now(UTC) - started).total_seconds()
    with tools.backend() as client:
        client.post(
            f"/api/claims/{claim_id}/work",
            json={
                "run_id": run["run_id"] if run else None,
                "started_at": started.isoformat(),
                "seconds": seconds,
            },
        ).raise_for_status()


def drive(
    claim_graph: ClaimGraph,
    claim_id: str,
    thread_id: str,
    start: Any,
    run: Run | None,
) -> str:
    """Run the graph on a thread, saving each step and posting it to the claim, and
    return the agent's last message. The time it works is recorded even if it fails;
    a pause for sign-off ends it, so the wait for a handler isn't counted."""
    reply = ""
    started = datetime.now(UTC)
    try:
        updates: Any = claim_graph.stream(
            start, thread(thread_id, run), stream_mode="updates", durability="sync"
        )
        for update in updates:
            for node, values in update.items():
                for kind, text in node_steps(node, values):
                    with tools.backend() as client:
                        client.post(
                            f"/api/claims/{claim_id}/steps",
                            json={"kind": kind, "text": text},
                        ).raise_for_status()
                if node == "agent" and values["messages"][-1].text:
                    reply = str(values["messages"][-1].text)
    finally:
        record_work(claim_id, run, started)
    return reply


def first_message(claim_id: str) -> dict[str, Any]:
    """The graph's input for a claim worked from a clean start."""
    return {
        "messages": [HumanMessage(f"Work claim {claim_id}.")],
        "claim_id": claim_id,
    }


def start(
    claim_id: str,
    thread_id: str,
    llm: BaseChatModel | None = None,
    *,
    run: Run | None = None,
) -> str:
    """Work one waiting claim from a clean start in a new thread, recording each step
    on the claim, and return the claim agent's final reply."""
    with tools.backend() as client:
        client.post(
            f"/api/claims/{claim_id}/start", json={"thread_id": thread_id}
        ).raise_for_status()
    return drive(
        claim_graph(llm, run), claim_id, thread_id, first_message(claim_id), run
    )


def carry_on(
    claim_id: str,
    llm: BaseChatModel | None = None,
    *,
    run: Run | None = None,
    only_after_sign_off: bool = False,
) -> str | None:
    """Carry on with a claim from its thread's last checkpoint: resume it after a
    sign-off, or after a stop partway. Only after a sign-off, for the agent's service,
    which leaves a thread that isn't paused to the graph still running it. Return the
    agent's last message, or None when there was nothing to carry on."""
    record = graph.claim(claim_id)
    thread_id = record["thread_id"]
    if thread_id is None:
        return None
    claim_graph_ = claim_graph(llm, run)
    state = claim_graph_.get_state(thread(thread_id))
    if state.interrupts:
        if record["sign_off"] is None:
            return None
        resume_with: Any = Command(resume=record["sign_off"])
    elif only_after_sign_off:
        return None
    elif state.next:
        resume_with = None
    elif not state.values:
        resume_with = first_message(claim_id)
    else:
        return None
    return drive(claim_graph_, claim_id, thread_id, resume_with, run)
