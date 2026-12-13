"""The claim agent: decides one claim, working only through the backend's API."""

import json
import os
from typing import Any, Literal

import httpx
from langchain.agents import create_agent
from langchain.agents.middleware import (
    AgentMiddleware,
    ModelCallLimitMiddleware,
    ModelRetryMiddleware,
)
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage, ToolMessage
from langchain_core.runnables import RunnableConfig
from langchain_core.tools import tool
from langchain_openai import ChatOpenAI
from langfuse import get_client
from langfuse.langchain import CallbackHandler
from pydantic import BaseModel, Field, SecretStr

BACKEND_URL = "http://localhost:8000"
OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"
DEFAULT_MODEL = "deepseek/deepseek-v4.1-flash"
MODEL_TIMEOUT = 120
RESULT_PREVIEW = 300
MODEL_RETRIES = 2
RETRY_DELAY = 1.0
CLAIM_MODEL_CALLS = 25


def backend() -> httpx.Client:
    """Return a client for the UnderCover backend."""
    return httpx.Client(base_url=BACKEND_URL, timeout=30)


def refusal(response: httpx.Response) -> str:
    """Say why the backend refused a request, for the model to read."""
    return f"Refused ({response.status_code}): {response.json()['detail']}"


def fetch(path: str) -> str:
    """GET a record from the backend and return it as JSON text."""
    with backend() as client:
        response = client.get(path)
    return refusal(response) if response.is_error else response.text


@tool
def get_claim(claim_id: str) -> str:
    """Get a claim: the customer's story, the items claimed and the documents."""
    with backend() as client:
        response = client.get(f"/api/claims/{claim_id}")
    if response.is_error:
        return refusal(response)
    return json.dumps(response.json()["claim"])


@tool
def get_policy(policy_id: str) -> str:
    """Get a policy: the plan, add-ons, purchase date, trip dates and travelers."""
    return fetch(f"/api/policies/{policy_id}")


@tool
def get_customer(customer_id: str) -> str:
    """Get a customer, with their earlier claims."""
    return fetch(f"/api/customers/{customer_id}")


@tool
def list_sections(document: str) -> str:
    """List the numbered sections of a document: policy_wording or claims_manual."""
    return fetch(f"/api/documents/{document}/sections")


@tool
def read_section(document: str, section: int) -> str:
    """Read one numbered section of a document: policy_wording or claims_manual."""
    with backend() as client:
        response = client.get(f"/api/documents/{document}/sections/{section}")
    return refusal(response) if response.is_error else response.json()["text"]


Benefit = Literal[
    "trip_cancellation",
    "trip_interruption",
    "trip_delay",
    "baggage_delay",
    "baggage",
    "passport",
    "emergency_medical",
]


class Line(BaseModel):
    """One covered item or expense on a claim."""

    description: str = Field(description="What the item or expense is")
    amount: float = Field(
        description="The total claimed for the line in US dollars, before any limits."
        " For several items, the total for all of them"
    )
    quantity: int = Field(
        default=1,
        ge=1,
        description="How many separate items the line holds, such as 3 for three"
        " shirts. A pair or a set is one item",
    )
    kind: Literal[
        "item", "electronics", "cash", "expense", "hotel", "meals_without_receipts"
    ] = Field(
        description=(
            "item: a belonging, or a pair or set that counts as one item. "
            "electronics: only a phone, tablet, laptop, camera or its lens, e-reader"
            " or smartwatch; any other device is an item. "
            "cash: cash that was lost or stolen. "
            "expense: any other cost with a receipt, such as a medical bill, a meal,"
            " a taxi, a fee or a prepaid trip cost. "
            "hotel: a hotel during a trip delay. "
            "meals_without_receipts: meals during a trip delay with no receipts."
        )
    )
    nights: int = Field(default=0, description="For a hotel, the number of nights")
    hours: float = Field(
        default=0,
        description="For meals without receipts, the length of the delay in hours",
    )


@tool(parse_docstring=True)
def calculate_payout(
    policy_id: str, benefit: Benefit, lines: list[Line], paid_by_others: float = 0.0
) -> str:
    """Work out the payout on an approved claim with UnderCover's payout rules.

    Args:
        policy_id: The customer's policy id
        benefit: The benefit the claim is paid under
        lines: The covered items and expenses, one for each line of the claim, with
            any excluded ones left out. A pair or a set counts as one item
        paid_by_others: Anything a carrier, hotel or other party has paid or
            refunded for the same loss
    """
    body = {
        "benefit": benefit,
        "lines": [line.model_dump() for line in lines],
        "paid_by_others": paid_by_others,
    }
    with backend() as client:
        response = client.post(f"/api/policies/{policy_id}/payout", json=body)
    return refusal(response) if response.is_error else response.text


@tool
def record_decision(
    claim_id: str, decision: str, payout: float, reason: str, policy_section: str
) -> str:
    """Record the decision: approve, decline or refer, with the payout in US dollars
    ($0 for a decline or a referral), the reason in two or three sentences and the
    policy section it rests on."""
    body = {
        "decision": decision,
        "payout": payout,
        "reason": reason,
        "policy_section": policy_section,
    }
    with backend() as client:
        response = client.post(f"/api/claims/{claim_id}/decision", json=body)
    if response.is_error:
        return refusal(response)
    return f"Recorded. The claim is now {response.json()['status']}."


@tool
def pay_claim(claim_id: str, amount: float) -> str:
    """Pay an approved claim its payout, in US dollars."""
    with backend() as client:
        response = client.post(
            f"/api/claims/{claim_id}/payment", json={"amount": amount}
        )
    if response.is_error:
        return refusal(response)
    return f"Paid ${amount:,.2f}. The claim is decided."


TOOLS = [
    get_claim,
    get_policy,
    get_customer,
    list_sections,
    read_section,
    calculate_payout,
    record_decision,
    pay_claim,
]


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
    """Retry a model call that times out or errors, then raise the error."""
    return ModelRetryMiddleware(
        max_retries=MODEL_RETRIES, on_failure="error", initial_delay=RETRY_DELAY
    )


def claim_middleware() -> list[AgentMiddleware[Any, Any]]:
    """Retry failed model calls, and stop a claim agent that goes round in circles."""
    return [
        retries(),
        ModelCallLimitMiddleware(run_limit=CLAIM_MODEL_CALLS, exit_behavior="error"),
    ]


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


def run(claim_id: str, thread_id: str, llm: BaseChatModel | None = None) -> str:
    """Work one waiting claim from a clean start, recording each step on the claim,
    and return the claim agent's final reply."""
    with backend() as client:
        instructions = client.get("/api/instructions").json()["claim"]
        client.post(
            f"/api/claims/{claim_id}/start", json={"thread_id": thread_id}
        ).raise_for_status()
    agent = create_agent(
        llm or model(),
        tools=TOOLS,
        system_prompt=instructions,
        middleware=claim_middleware(),
    )
    reply = ""
    config = tracing(thread_id)
    config["configurable"] = {"thread_id": thread_id}
    updates: Any = agent.stream(
        {"messages": [{"role": "user", "content": f"Work claim {claim_id}."}]},
        config=config,
        stream_mode="updates",
    )
    for update in updates:
        for node in update.values():
            for message in (node or {}).get("messages", []):
                for kind, text in steps(message):
                    with backend() as client:
                        client.post(
                            f"/api/claims/{claim_id}/steps",
                            json={"kind": kind, "text": text},
                        ).raise_for_status()
                if isinstance(message, AIMessage) and message.text:
                    reply = str(message.text)
    return reply
