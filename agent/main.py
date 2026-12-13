"""The claim agent: works one claim through its graph, recording each step on the claim.

`run` starts a waiting claim in a new thread. `carry_on` picks a claim up again from its
thread's last checkpoint: after a restart, or after a handler's sign-off.
"""

import json
import os
from typing import Any

from langchain.agents.middleware import ModelRetryMiddleware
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
DEFAULT_MODEL = "deepseek/deepseek-v4.1-flash"
MODEL_TIMEOUT = 120
RESULT_PREVIEW = 300

ClaimGraph = CompiledStateGraph[Any, Any, Any, Any]


def model() -> ChatOpenAI:
    """Return the model named in MODEL_NAME, or DeepSeek V4.1 Flash by default."""
    name = os.getenv("MODEL_NAME")
    return ChatOpenAI(
        model=name or DEFAULT_MODEL,
        base_url=OPENROUTER_BASE_URL,
        api_key=SecretStr(os.environ["OPENROUTER_API_KEY"]),
        reasoning_effort=None if name else "low",
        timeout=MODEL_TIMEOUT,
    )


def tracing(session_id: str) -> RunnableConfig:
    """Return the run config that traces to Langfuse in one session, when its keys
    are set."""
    if not os.getenv("LANGFUSE_PUBLIC_KEY"):
        return RunnableConfig()
    return RunnableConfig(
        callbacks=[CallbackHandler()],
        metadata={"langfuse_session_id": session_id},
    )


def flush_traces() -> None:
    """Send any traces still waiting to Langfuse."""
    if os.getenv("LANGFUSE_PUBLIC_KEY"):
        get_client().flush()


def retries() -> ModelRetryMiddleware:
    """Retry a model call of the queue agent that times out or errors."""
    return ModelRetryMiddleware(
        max_retries=graph.MODEL_RETRIES,
        on_failure="error",
        initial_delay=graph.RETRY_DELAY,
    )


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
    if node == "sign_off":
        return [("message", f"Signed off by {update['signed_off_by']}.")]
    if node == "pay":
        return [("message", f"Paid ${update['payout']:,.2f}.")]
    return [s for m in (update or {}).get("messages", []) for s in steps(m)]


def claim_graph(llm: BaseChatModel | None) -> ClaimGraph:
    """Build the claim graph on the instructions from the backend."""
    with tools.backend() as client:
        instructions = client.get("/api/instructions").json()["claim"]
    return graph.build_graph(llm or model(), graph.checkpointer(), instructions)


def thread(thread_id: str) -> RunnableConfig:
    """Return the config for one claim's thread, traced in its own session."""
    config = tracing(thread_id)
    config["configurable"] = {"thread_id": thread_id}
    return config


def drive(claim_graph: ClaimGraph, claim_id: str, thread_id: str, start: Any) -> str:
    """Run the graph on a thread, saving each step, posting it to the claim, and
    return the agent's last message."""
    reply = ""
    updates: Any = claim_graph.stream(
        start, thread(thread_id), stream_mode="updates", durability="sync"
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
    return reply


def first_message(claim_id: str) -> dict[str, Any]:
    """The graph's input for a claim worked from a clean start."""
    return {
        "messages": [HumanMessage(f"Work claim {claim_id}.")],
        "claim_id": claim_id,
    }


def run(claim_id: str, thread_id: str, llm: BaseChatModel | None = None) -> str:
    """Work one waiting claim from a clean start in a new thread, recording each step
    on the claim, and return the claim agent's final reply."""
    with tools.backend() as client:
        client.post(
            f"/api/claims/{claim_id}/start", json={"thread_id": thread_id}
        ).raise_for_status()
    return drive(claim_graph(llm), claim_id, thread_id, first_message(claim_id))


def carry_on(claim_id: str, llm: BaseChatModel | None = None) -> str:
    """Carry on with a claim from its thread's last checkpoint: resume it after a
    sign-off, or after a stop partway. Return the agent's last message."""
    record = graph.claim(claim_id)
    thread_id = record["thread_id"]
    claim_graph_ = claim_graph(llm)
    state = claim_graph_.get_state(thread(thread_id))
    if state.interrupts:
        if record["sign_off"] is None:
            return ""
        start: Any = Command(resume=record["sign_off"])
    elif state.next:
        start = None
    elif not state.values:
        start = first_message(claim_id)
    else:
        return ""
    return drive(claim_graph_, claim_id, thread_id, start)


def waiting_for_sign_off(claim_id: str, llm: BaseChatModel | None = None) -> bool:
    """Say whether a claim's thread is paused, waiting for a handler's sign-off."""
    thread_id = graph.claim(claim_id)["thread_id"]
    if thread_id is None:
        return False
    return bool(claim_graph(llm).get_state(thread(thread_id)).interrupts)
