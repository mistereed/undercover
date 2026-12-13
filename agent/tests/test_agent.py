from itertools import count
from typing import Any

import pytest
from langchain.agents.middleware.model_call_limit import ModelCallLimitExceededError
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langfuse.langchain import CallbackHandler

from agent import main
from agent.tests.conftest import FlakyModel, StubModel, call


def decision(claim_id, payout):
    return {
        "claim_id": claim_id,
        "decision": "approve",
        "payout": payout,
        "reason": "The loss is covered.",
        "policy_section": "3. Trip Delay",
    }


def replies(claim_id, payout, final):
    return [
        AIMessage(
            content="", tool_calls=[call("get_claim", {"claim_id": claim_id}, "1")]
        ),
        AIMessage(
            content="",
            tool_calls=[
                call("get_policy", {"policy_id": "POL-2001"}, "2"),
                call("get_customer", {"customer_id": "CUS-3001"}, "3"),
                call("list_sections", {"document": "claims_manual"}, "4"),
            ],
        ),
        AIMessage(
            content="",
            tool_calls=[
                call("read_section", {"document": "policy_wording", "section": 3}, "7"),
                call("read_section", {"document": "claims_manual", "section": 9}, "8"),
            ],
        ),
        AIMessage(
            content="The delay is covered.",
            tool_calls=[call("record_decision", decision(claim_id, payout), "5")],
        ),
        AIMessage(
            content="",
            tool_calls=[
                call("pay_claim", {"claim_id": claim_id, "amount": payout}, "6")
            ],
        ),
        AIMessage(content=final),
    ]


def stub(claim_id, payout, final):
    return StubModel(messages=iter(replies(claim_id, payout, final)))


def test_run_decides_and_pays_a_claim_under_the_limit(api):
    reply = main.run(
        "CLM-1001", "t1", stub("CLM-1001", 420, "CLM-1001 approved, $420.00.")
    )
    assert reply == "CLM-1001 approved, $420.00."
    claim = api.get("/api/claims/CLM-1001").json()
    assert claim["status"] == "decided"
    assert claim["payment"]["amount"] == 420.0
    kinds = [s["kind"] for s in claim["steps"]]
    assert kinds[:3] == ["tool_call", "tool_result", "tool_call"]
    assert kinds[-1] == "message"
    assert claim["steps"][0]["text"] == 'get_claim {"claim_id": "CLM-1001"}'
    assert any(s["text"] == "The delay is covered." for s in claim["steps"])
    texts = [s["text"] for s in claim["steps"]]
    assert 'read_section {"document": "claims_manual", "section": 9}' in texts
    assert any(t.startswith("read_section: ## 9. Repeat claims") for t in texts)
    assert any(t.startswith('list_sections: [{"number":1') for t in texts)


def test_run_retries_a_model_call_that_fails(api):
    flaky = FlakyModel(messages=iter(replies("CLM-1001", 420, "Approved.")))
    assert main.run("CLM-1001", "t4", flaky) == "Approved."
    assert api.get("/api/claims/CLM-1001").json()["status"] == "decided"


def test_run_raises_when_the_model_keeps_failing(api):
    flaky = FlakyModel(messages=iter([]), failures=main.MODEL_RETRIES + 1)
    with pytest.raises(TimeoutError):
        main.run("CLM-1001", "t5", flaky)


def test_a_claim_agent_that_never_stops_is_cut_off(api):
    endless = (
        AIMessage(
            content="",
            tool_calls=[call("get_claim", {"claim_id": "CLM-1001"}, str(n))],
        )
        for n in count()
    )
    with pytest.raises(ModelCallLimitExceededError):
        main.run("CLM-1001", "t6", StubModel(messages=endless))
    steps = api.get("/api/claims/CLM-1001").json()["steps"]
    assert len([s for s in steps if s["kind"] == "tool_call"]) == (
        main.CLAIM_MODEL_CALLS
    )


def test_run_leaves_a_claim_over_the_limit_for_sign_off(api):
    main.run("CLM-1002", "t2", stub("CLM-1002", 1250, "Waiting for sign-off."))
    claim = api.get("/api/claims/CLM-1002").json()
    assert claim["status"] == "awaiting_sign_off"
    assert claim["payment"] is None
    assert any("Refused (403)" in s["text"] for s in claim["steps"])


def test_run_needs_a_waiting_claim(api):
    api.post("/api/claims/CLM-1001/start", json={"thread_id": "t0"})
    with pytest.raises(Exception, match="409"):
        main.run("CLM-1001", "t3", stub("CLM-1001", 420, "done"))


def test_tools_report_what_the_backend_refuses(api):
    assert main.get_claim.invoke({"claim_id": "CLM-9999"}).startswith("Refused (404)")
    assert main.get_policy.invoke({"policy_id": "POL-9999"}).startswith("Refused (404)")
    unknown = main.read_section.invoke({"document": "evals", "section": 1})
    assert unknown.startswith("Refused (404): No document evals")
    refused = main.record_decision.invoke(decision("CLM-1001", 420))
    assert refused == "Refused (409): Claim CLM-1001 is waiting"


def test_steps_shorten_long_tool_results():
    message = ToolMessage(content="x" * 1000, name="read_section", tool_call_id="1")
    [(kind, text)] = main.steps(message)
    assert kind == "tool_result"
    assert len(text) == len("read_section: ") + main.RESULT_PREVIEW + 1
    assert main.steps(HumanMessage(content="hi")) == []


def test_model_name(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
    monkeypatch.delenv("MODEL_NAME", raising=False)
    default = main.model()
    assert default.model_name == "deepseek/deepseek-v4.1-flash"
    assert default.reasoning_effort == "low"
    monkeypatch.setenv("MODEL_NAME", "openrouter/free")
    assert main.model().model_name == "openrouter/free"
    assert main.model().reasoning_effort is None


def test_the_claim_agent_has_the_section_tools():
    names = [t.name for t in main.TOOLS]
    assert names == [
        "get_claim",
        "get_policy",
        "get_customer",
        "list_sections",
        "read_section",
        "calculate_payout",
        "record_decision",
        "pay_claim",
    ]


def test_the_claim_agent_works_out_the_payout_with_the_tool(api):
    lines = [
        {"description": "Hotel, meals and taxis", "amount": 420, "kind": "expense"}
    ]
    payout_args = {"policy_id": "POL-2001", "benefit": "trip_delay", "lines": lines}
    script = [
        AIMessage(content="", tool_calls=[call("calculate_payout", payout_args, "1")]),
        AIMessage(
            content="",
            tool_calls=[call("record_decision", decision("CLM-1001", 420), "2")],
        ),
        AIMessage(
            content="",
            tool_calls=[
                call("pay_claim", {"claim_id": "CLM-1001", "amount": 420}, "3")
            ],
        ),
        AIMessage(content="CLM-1001 approved, $420.00."),
    ]
    main.run("CLM-1001", "t7", StubModel(messages=iter(script)))
    claim = api.get("/api/claims/CLM-1001").json()
    results = [s["text"] for s in claim["steps"] if s["kind"] == "tool_result"]
    assert results[0].startswith('calculate_payout: {"calculation":')
    assert '"payout":420.0' in results[0]
    assert claim["decision"]["payout"] == 420
    assert claim["payment"]["amount"] == 420


def test_the_payout_tool_reports_an_unknown_policy(api):
    args = {"policy_id": "POL-9999", "benefit": "baggage", "lines": []}
    assert main.calculate_payout.invoke(args).startswith("Refused (404)")


def test_claims_are_traced_in_a_langfuse_session_only_with_keys(monkeypatch):
    assert not main.tracing("CLM-1001-abc")
    monkeypatch.setenv("LANGFUSE_PUBLIC_KEY", "pk-test")
    monkeypatch.setenv("LANGFUSE_SECRET_KEY", "sk-test")
    config: dict[str, Any] = dict(main.tracing("CLM-1001-abc"))
    assert config["metadata"] == {"langfuse_session_id": "CLM-1001-abc"}
    [handler] = config["callbacks"]
    assert isinstance(handler, CallbackHandler)
