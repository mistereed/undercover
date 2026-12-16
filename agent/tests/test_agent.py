from itertools import count
from typing import Any

import pytest
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langfuse.langchain import CallbackHandler

from agent import graph, harness, main, tools
from agent.tests.conftest import FlakyModel, StubModel, call, in_run
from backend.tests.sign_in import as_


def decision(claim_id, payout, verdict="approve"):
    return {
        "claim_id": claim_id,
        "decision": verdict,
        "payout": payout,
        "reason": "The loss is covered.",
        "policy_section": "3. Trip Delay",
    }


def act(name, args, call_id, content=""):
    return AIMessage(content=content, tool_calls=[call(name, args, call_id)])


def replies(claim_id, payout, final):
    return [
        act("get_claim", {"claim_id": claim_id}, "1"),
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
        act(
            "record_decision",
            decision(claim_id, payout),
            "5",
            content="The delay is covered.",
        ),
        AIMessage(content=final),
    ]


def stub(claim_id, payout, final):
    return StubModel(messages=iter(replies(claim_id, payout, final)))


def texts(api, claim_id):
    return [s["text"] for s in api.get(f"/api/claims/{claim_id}").json()["steps"]]


def thread_state(claim_id, thread_id):
    claim_graph = main.claim_graph(StubModel(messages=iter([])))
    return claim_graph.get_state(main.thread(thread_id))


def test_a_claim_under_the_limit_is_paid_by_the_pay_step(api):
    reply = main.start(
        "CLM-1001", "t1", stub("CLM-1001", 420, "CLM-1001 approved, $420.00.")
    )
    assert reply == "CLM-1001 approved, $420.00."
    claim = api.get("/api/claims/CLM-1001").json()
    assert claim["status"] == "decided"
    assert claim["payment"]["amount"] == 420.0
    assert claim["thread_id"] == "t1"
    steps = [s["text"] for s in claim["steps"]]
    assert steps[0] == 'get_claim {"claim_id": "CLM-1001"}'
    assert "The delay is covered." in steps
    assert 'read_section {"document": "claims_manual", "section": 9}' in steps
    assert any(t.startswith("read_section: ## 9. Repeat claims") for t in steps)
    assert any(t.startswith('list_sections: [{"number":1') for t in steps)
    assert steps[-1] == "Paid $420.00."
    assert not any("pay_claim" in t for t in steps)


def test_an_approval_over_the_limit_waits_for_a_sign_off(api):
    main.start("CLM-1002", "t2", stub("CLM-1002", 1250, "Waiting for sign-off."))
    claim = api.get("/api/claims/CLM-1002").json()
    assert claim["status"] == "awaiting_sign_off"
    assert claim["payment"] is None
    assert claim["steps"][-1]["text"] == "Waiting for a handler to sign off $1,250.00."
    state = thread_state("CLM-1002", "t2")
    assert state.next == ("sign_off",)
    assert state.values["payout"] == 1250
    assert len(state.values["messages"]) == 13


def test_a_sign_off_resumes_the_thread_and_pays_once(api):
    main.start("CLM-1002", "t2", stub("CLM-1002", 1250, "Waiting for sign-off."))
    api.post("/api/claims/CLM-1002/sign-off", headers=as_("Dana"))
    main.carry_on("CLM-1002", StubModel(messages=iter([])))
    claim = api.get("/api/claims/CLM-1002").json()
    assert claim["status"] == "decided"
    assert claim["payment"]["amount"] == 1250.0
    assert claim["payment"]["signed_off_by"] == "Dana Whitfield"
    assert claim["payment"]["signed_off_at"]
    assert texts(api, "CLM-1002")[-2:] == [
        "Signed off by Dana Whitfield. The agent pays it next.",
        "Paid $1,250.00.",
    ]
    assert main.carry_on("CLM-1002", StubModel(messages=iter([]))) is None
    assert texts(api, "CLM-1002")[-1] == "Paid $1,250.00."
    assert thread_state("CLM-1002", "t2").next == ()


def test_a_claim_still_waiting_for_its_sign_off_is_not_resumed(api):
    main.start("CLM-1002", "t2", stub("CLM-1002", 1250, "Waiting for sign-off."))
    assert main.carry_on("CLM-1002", StubModel(messages=iter([]))) is None
    assert api.get("/api/claims/CLM-1002").json()["status"] == "awaiting_sign_off"


def test_a_sign_off_before_the_pause_is_found_and_paid_without_a_pause(api):
    def script():
        yield act("record_decision", decision("CLM-1002", 1250), "1")
        api.post("/api/claims/CLM-1002/sign-off", headers=as_("Dana"))
        yield AIMessage(content="Approved, waiting for sign-off.")

    main.start("CLM-1002", "t3", StubModel(messages=script()))
    claim = api.get("/api/claims/CLM-1002").json()
    assert claim["status"] == "decided"
    assert claim["payment"]["signed_off_by"] == "Dana Whitfield"
    assert not any(
        t.startswith("Waiting for a handler") for t in texts(api, "CLM-1002")
    )


@pytest.mark.parametrize("verdict", ["decline", "refer"])
def test_a_decline_or_referral_ends_with_no_payment(api, verdict):
    script = [
        act("record_decision", decision("CLM-1001", 0, verdict), "1"),
        AIMessage(content=f"CLM-1001 {verdict}."),
    ]
    main.start("CLM-1001", "t4", StubModel(messages=iter(script)))
    claim = api.get("/api/claims/CLM-1001").json()
    assert claim["status"] == "decided"
    assert claim["payment"] is None


def test_a_refusal_goes_back_to_the_model_which_corrects_it(api):
    script = [
        act("record_decision", decision("CLM-1001", 50, "decline"), "1"),
        act("record_decision", decision("CLM-1001", 0, "decline"), "2"),
        AIMessage(content="CLM-1001 declined."),
    ]
    main.start("CLM-1001", "t5", StubModel(messages=iter(script)))
    assert "record_decision: Refused (422): A decline has a payout of $0" in texts(
        api, "CLM-1001"
    )
    assert api.get("/api/claims/CLM-1001").json()["status"] == "decided"


def test_a_model_call_that_fails_once_is_retried(api):
    flaky = FlakyModel(messages=iter(replies("CLM-1001", 420, "Approved.")))
    assert main.start("CLM-1001", "t6", flaky) == "Approved."
    assert api.get("/api/claims/CLM-1001").json()["status"] == "decided"


def test_run_raises_when_the_model_keeps_failing(api):
    flaky = FlakyModel(messages=iter([]), failures=graph.MODEL_RETRIES + 1)
    with pytest.raises(TimeoutError):
        main.start("CLM-1001", "t7", flaky)


def test_a_claim_agent_that_never_stops_is_cut_off_and_released(api):
    endless = (act("get_claim", {"claim_id": "CLM-1001"}, str(n)) for n in count())
    line = harness.start_one("CLM-1001", StubModel(messages=endless))
    assert line.startswith("CLM-1001  put back in the queue to try again")
    assert "Stopped after 30 model calls" in line
    calls = [t for t in texts(api, "CLM-1001") if t.startswith("get_claim {")]
    assert len(calls) == graph.MODEL_CALL_LIMIT


def test_run_needs_a_waiting_claim(api):
    api.post("/api/claims/CLM-1001/start", json={"thread_id": "t0"})
    with pytest.raises(Exception, match="409"):
        main.start("CLM-1001", "t8", stub("CLM-1001", 420, "done"))


def test_the_graph_has_the_five_steps():
    claim_graph = graph.build_graph(
        StubModel(messages=iter([])), graph.InMemorySaver(), "Work the claim."
    )
    mermaid = claim_graph.get_graph().draw_mermaid()
    for edge in [
        "__start__ --> agent",
        "agent -.-> tools",
        "agent -.-> check",
        "tools --> agent",
        "check -.-> sign_off",
        "check -.-> pay",
        "check -.-> __end__",
        "sign_off --> pay",
        "pay --> __end__",
    ]:
        assert edge in mermaid, edge


def test_tools_report_what_the_backend_refuses(api):
    assert tools.get_claim.invoke({"claim_id": "CLM-9999"}).startswith("Refused (404)")
    assert tools.get_policy.invoke({"policy_id": "POL-9999"}).startswith(
        "Refused (404)"
    )
    unknown = tools.read_section.invoke({"document": "evals", "section": 1})
    assert unknown.startswith("Refused (404): No document evals")
    refused = tools.record_decision.invoke(decision("CLM-1001", 420))
    assert refused == "Refused (409): Claim CLM-1001 is waiting"


def test_steps_shorten_long_tool_results():
    message = ToolMessage(content="x" * 1000, name="read_section", tool_call_id="1")
    [(kind, text)] = main.steps(message)
    assert kind == "tool_result"
    assert len(text) == len("read_section: ") + main.RESULT_PREVIEW + 1
    assert main.steps(HumanMessage(content="hi")) == []


def test_the_model_is_the_versions_at_its_reasoning_effort(api, monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
    first = main.configuration(1)
    assert main.model(first).model_name == "openai/gpt-6-luna"
    assert main.model(first).reasoning_effort == "low"
    assert main.model({**first, "reasoning_effort": "none"}).reasoning_effort == "none"
    monkeypatch.setenv("MODEL_NAME", "openrouter/free")
    free = main.configuration()
    assert (free["model"], free["reasoning_effort"]) == ("openrouter/free", "default")
    assert main.model(free).reasoning_effort is None


def test_the_claim_agent_has_the_section_and_payout_tools_and_cannot_pay():
    names = [t.name for t in tools.TOOLS]
    assert names == [
        "get_claim",
        "get_policy",
        "get_customer",
        "list_sections",
        "read_section",
        "calculate_payout",
        "record_decision",
    ]


def test_the_claim_agent_works_out_the_payout_with_the_tool(api):
    lines = [
        {"description": "Hotel, meals and taxis", "amount": 420, "kind": "expense"}
    ]
    payout_args = {"policy_id": "POL-2001", "benefit": "trip_delay", "lines": lines}
    script = [
        act("calculate_payout", payout_args, "1"),
        act("record_decision", decision("CLM-1001", 420), "2"),
        AIMessage(content="CLM-1001 approved, $420.00."),
    ]
    main.start("CLM-1001", "t9", StubModel(messages=iter(script)))
    claim = api.get("/api/claims/CLM-1001").json()
    results = [s["text"] for s in claim["steps"] if s["kind"] == "tool_result"]
    assert results[0].startswith('calculate_payout: {"calculation":')
    assert '"payout":420.0' in results[0]
    assert claim["decision"]["payout"] == 420
    assert claim["payment"]["amount"] == 420


def test_the_payout_tool_reports_an_unknown_policy(api):
    args = {"policy_id": "POL-9999", "benefit": "baggage", "lines": []}
    assert tools.calculate_payout.invoke(args).startswith("Refused (404)")


def test_claims_are_traced_in_a_langfuse_session_only_with_keys(monkeypatch):
    assert not main.tracing("CLM-1001-abc", [])
    monkeypatch.setenv("LANGFUSE_PUBLIC_KEY", "pk-test")
    monkeypatch.setenv("LANGFUSE_SECRET_KEY", "sk-test")
    config: dict[str, Any] = dict(main.thread("CLM-1001-abc"))
    assert config["metadata"] == {"langfuse_session_id": "CLM-1001-abc"}
    assert config["configurable"] == {"thread_id": "CLM-1001-abc", "run": None}
    [handler] = config["callbacks"]
    assert isinstance(handler, CallbackHandler)


def test_a_claim_in_a_run_is_tagged_with_it_in_langfuse(monkeypatch):
    monkeypatch.setenv("LANGFUSE_PUBLIC_KEY", "pk-test")
    monkeypatch.setenv("LANGFUSE_SECRET_KEY", "sk-test")
    config: dict[str, Any] = dict(main.thread("CLM-1001-abc", in_run(7)))
    assert config["metadata"] == {
        "langfuse_session_id": "CLM-1001-abc",
        "langfuse_tags": ["run-7"],
    }
    assert config["configurable"] == {"thread_id": "CLM-1001-abc", "run": 7}
    in_round: dict[str, Any] = dict(main.thread("CLM-1101-E9-abc", in_run(9, 3)))
    assert in_round["metadata"]["langfuse_tags"] == ["run-9", "round-3"]
