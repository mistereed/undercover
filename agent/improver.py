"""The improver: a second agent that improves the claim agent's configuration, in the
style of labs/week2day5.ipynb.

A round runs any evaluations the current version still lacks. The improver then follows
its recipe with four tools: it reads the results, proposes a change, runs the
evaluations and proposes a new recipe. It pauses at each proposal, with its progress
saved, until a handler answers on the dashboard. The backend keeps the round's records,
its spending limit and the rule that keeps or rolls back a version.
"""

import contextvars
import json
import os
from typing import Any

from langchain.agents import create_agent
from langchain.agents.middleware import (
    AgentMiddleware,
    HumanInTheLoopMiddleware,
    ModelCallLimitMiddleware,
)
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage
from langchain_core.runnables import RunnableConfig
from langchain_core.tools import BaseTool, tool
from langchain_openai import ChatOpenAI
from langgraph.types import Command
from pydantic import SecretStr

from agent import dispatcher, graph, improver_api, main
from agent.harness import ClaimModel
from agent.improver_api import RefusedError, RoundWork

MODEL = "openai/gpt-6-luna"
REASONING_EFFORT = "medium"
MODEL_TIMEOUT = 300
MODEL_RETRIES = 5
MODEL_CALL_LIMIT = 30
EVALUATIONS = ("evaluation", "held_out", "held_out")
PROPOSES = {"propose_change": "change", "propose_recipe": "recipe"}
APPROVAL = {"allowed_decisions": ["approve", "reject"]}
LIMIT_SPENT = "The round spent its limit on the current version's first evaluations"
START = "Please carry out one round of your recipe."

INSTRUCTIONS = """You improve the configuration of UnderCover's claim agent, an AI \
agent that decides travel insurance claims. Its configuration is its instructions, its \
model and its reasoning effort.

A good round ends with a version that decides unseen claims more like our handlers do, \
or explains its decisions better, without costing much more or taking much longer. The \
held-out claims, which you never see, decide whether a version is kept. So a change \
works when it teaches something true of many claims, and fails when it only fits the \
claims you read about. A change never names a claim, a customer or an amount from one.

The claim agent works from:
- its instructions, which are the part you can rewrite
- the claim, the customer's policy and their earlier claims, which it looks up
- the policy wording and the claims manual, which it lists and reads by section
- a tool that works out the payout on an approved claim with our payout rules
It records one decision on each claim: approve, decline or refer, with the payout, the \
reason and the policy section it rests on. A payout over the approval limit waits for \
a handler, which the platform takes care of.

A handler reads every change and every new recipe before it takes effect, so give a \
reason that says what you saw and why this should help, in a few plain sentences \
without Markdown. When one is rejected, use the handler's reason to propose something \
better.

Follow your recipe. It's yours, and you may improve it once a round.

# Your recipe

{recipe}
"""


def improver_model() -> ChatOpenAI:
    """Return the improver's model: GPT-6 Luna at medium, or MODEL_NAME's. It makes
    one tool call at a time, so a reply never holds two proposals."""
    only = os.getenv("MODEL_NAME")
    return ChatOpenAI(
        model=only or MODEL,
        base_url=main.OPENROUTER_BASE_URL,
        api_key=SecretStr(os.environ["OPENROUTER_API_KEY"]),
        reasoning_effort=None if only else REASONING_EFFORT,
        timeout=MODEL_TIMEOUT,
        max_retries=MODEL_RETRIES,
        model_kwargs={"parallel_tool_calls": False},
    )


class RoundRecords(AgentMiddleware):
    """Keeps a round's records as the improver works: it makes no model call once the
    round is stopped, and records what each call cost."""

    def __init__(self, round_id: int) -> None:
        super().__init__()
        self.round_id = round_id

    def before_model(self, state: Any, runtime: Any) -> None:
        """Stop before a model call when the round has been stopped."""
        if not improver_api.may_go_on(self.round_id):
            raise improver_api.RoundClosedError(409, "The round has stopped.")

    def after_model(self, state: Any, runtime: Any) -> None:
        """Record a model call's tokens and cost, as OpenRouter reports them."""
        reply = state["messages"][-1]
        usage = reply.usage_metadata or {}
        improver_api.record_call(
            self.round_id,
            usage.get("input_tokens", 0),
            usage.get("output_tokens", 0),
            reply.response_metadata.get("token_usage", {}).get("cost") or 0.0,
        )


def evaluate(work: RoundWork, eval_set: str, claim_model: ClaimModel) -> bool:
    """Run one of a round's evaluations, in a context of its own so it saves nothing
    into the improver's thread, and say whether it finished."""
    round_id = work["round_id"]
    return contextvars.Context().run(
        dispatcher.evaluate_in_round,
        round_id,
        eval_set,
        work["agents_at_once"],
        claim_model,
        lambda: improver_api.may_start_claim(round_id),
    )


def improver_tools(work: RoundWork, claim_model: ClaimModel) -> list[BaseTool]:
    """Make the improver's four tools for one round."""
    round_id = work["round_id"]

    @tool
    def read_results() -> str:
        """Read the current version of the claim agent's configuration, its scores,
        its mistakes and weakest explanations on the evaluation set, the earlier
        rounds, the objectives, the spending limit and the models allowed."""
        return json.dumps(improver_api.read_results(round_id), indent=2)

    @tool(parse_docstring=True)
    def propose_change(
        instructions: str, model: str, reasoning_effort: str, reason: str
    ) -> str:
        """Propose a new version of the claim agent's configuration. A handler reviews
        it before it's saved.

        Args:
            instructions: The claim agent's complete instructions
            model: One of the models allowed
            reasoning_effort: A reasoning effort allowed for that model
            reason: What you saw in the results, and why this should improve them
        """
        return "Approved and saved as a new version. Run the evaluation next."

    @tool
    def run_evaluation() -> str:
        """Run the new version once on the evaluation set and twice on the held-out
        set. The backend then keeps it or rolls it back."""
        try:
            check = improver_api.check_spending(round_id)
        except improver_api.RoundClosedError:
            raise
        except RefusedError as refusal:
            return refusal.detail
        if not check["affordable"]:
            return f"Refused, and the version is rolled back. {check['why']}."
        for number, eval_set in enumerate(EVALUATIONS, 1):
            improver_api.record_stage(round_id, "evaluations", number)
            if not evaluate(work, eval_set, claim_model):
                break
        return json.dumps(improver_api.record_verdict(round_id), indent=2)

    @tool(parse_docstring=True)
    def propose_recipe(recipe: str, reason: str) -> str:
        """Propose a new version of your recipe for improving the claim agent. A
        handler reviews it before it's saved.

        Args:
            recipe: The complete new recipe
            reason: What this round showed, and why the new recipe should lead to
                better changes
        """
        return "Approved and saved. The next round follows it."

    return [read_results, propose_change, run_evaluation, propose_recipe]


def build_improver(
    work: RoundWork, llm: BaseChatModel | None, claim_model: ClaimModel
) -> Any:
    """Build the improver for one round, with its recipe in its instructions, its
    model calls capped and every proposal waiting for a handler."""
    approval: Any = dict.fromkeys(PROPOSES, APPROVAL)
    middleware: Any = [
        ModelCallLimitMiddleware(thread_limit=MODEL_CALL_LIMIT),
        HumanInTheLoopMiddleware(interrupt_on=approval),
        RoundRecords(work["round_id"]),
    ]
    return create_agent(
        model=llm or improver_model(),
        tools=improver_tools(work, claim_model),
        system_prompt=INSTRUCTIONS.format(recipe=work["recipe"]),
        middleware=middleware,
        checkpointer=graph.checkpointer(),
    )


def round_config(work: RoundWork) -> RunnableConfig:
    """Return the config for a round's thread, with all of it in one Langfuse session
    named after the round."""
    name = f"round-{work['round_id']}"
    config = main.tracing(name, [name])
    config["configurable"] = {"thread_id": work["thread_id"]}
    config["run_name"] = f"Improver round {work['round_id']}"
    return config


def last_words(result: dict[str, Any]) -> str | None:
    """Return what the improver said as it finished."""
    last = result["messages"][-1]
    return str(last.text) or None if isinstance(last, AIMessage) else None


def follow_recipe(
    work: RoundWork,
    next_input: Any,
    llm: BaseChatModel | None,
    claim_model: ClaimModel,
) -> None:
    """Run the improver until it waits for a handler or finishes. A proposal the
    backend refuses, such as a model that isn't allowed, goes straight back to it."""
    round_id = work["round_id"]
    improver = build_improver(work, llm, claim_model)
    while True:
        result = improver.invoke(next_input, round_config(work), durability="sync")
        if "__interrupt__" not in result:
            improver_api.finish_round(round_id, stopped=False, note=last_words(result))
            clear_progress(work)
            return
        [request] = result["__interrupt__"][0].value["action_requests"]
        proposal = {"kind": PROPOSES[request["name"]], **request["args"]}
        try:
            improver_api.record_proposal(round_id, proposal)
        except improver_api.RoundClosedError:
            raise
        except RefusedError as refusal:
            next_input = answer(approved=False, reason=refusal.detail)
        else:
            return


def answer(*, approved: bool, reason: str) -> Command[Any]:
    """Make the input that resumes the improver with an approval or a rejection."""
    decision = (
        {"type": "approve"} if approved else {"type": "reject", "message": reason}
    )
    return Command(resume={"decisions": [decision]})


def clear_progress(work: RoundWork) -> None:
    """Delete a round's saved progress, once nothing will carry it on."""
    graph.checkpointer().delete_thread(work["thread_id"])


def first_evaluations(work: RoundWork, claim_model: ClaimModel) -> bool:
    """Run the evaluations the current version still lacks, and say whether they all
    finished."""
    needed = work["first_evaluations"]
    for number, eval_set in enumerate(needed, len(EVALUATIONS) - len(needed) + 1):
        improver_api.record_stage(work["round_id"], "first_evaluations", number)
        if not evaluate(work, eval_set, claim_model):
            return False
    return True


def start(work: RoundWork, llm: BaseChatModel | None, claim_model: ClaimModel) -> None:
    """Work a new round up to its first proposal."""
    round_id = work["round_id"]
    if not first_evaluations(work, claim_model):
        improver_api.finish_round(round_id, stopped=True, note=LIMIT_SPENT)
        return
    improver_api.record_stage(round_id, "improver_working")
    message = {"messages": [{"role": "user", "content": START}]}
    follow_recipe(work, message, llm, claim_model)


def carry_on(
    work: RoundWork,
    approved: bool,
    reason: str,
    llm: BaseChatModel | None,
    claim_model: ClaimModel,
) -> None:
    """Carry a round on with a handler's answer to its proposal."""
    follow_recipe(work, answer(approved=approved, reason=reason), llm, claim_model)
