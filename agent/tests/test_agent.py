import runpy

import pytest
from fastapi.testclient import TestClient
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from agent import cli, main
from backend.main import app
from backend.seed import seed


class StubModel(GenericFakeChatModel):
    """A chat model that gives scripted replies in place of a real model."""

    def bind_tools(self, tools, **kwargs):
        return self


def call(name, args, call_id):
    return {"name": name, "args": args, "id": call_id}


def decision(claim_id, payout):
    return {
        "claim_id": claim_id,
        "decision": "approve",
        "payout": payout,
        "reason": "The loss is covered.",
        "policy_section": "3. Trip Delay",
    }


def stub(claim_id, payout, final):
    replies = [
        AIMessage(
            content="", tool_calls=[call("get_claim", {"claim_id": claim_id}, "1")]
        ),
        AIMessage(
            content="",
            tool_calls=[
                call("get_policy", {"policy_id": "POL-2001"}, "2"),
                call("get_customer", {"customer_id": "CUS-3001"}, "3"),
                call("get_policy_wording", {}, "4"),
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
    return StubModel(messages=iter(replies))


@pytest.fixture
def api(tmp_path, monkeypatch) -> TestClient:
    monkeypatch.setenv("UNDERCOVER_DB", str(tmp_path / "test.db"))
    seed()
    monkeypatch.setattr(main, "backend", lambda: TestClient(app))
    return TestClient(app)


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


def test_run_leaves_a_claim_over_the_limit_for_sign_off(api):
    main.run("CLM-1002", "t2", stub("CLM-1002", 1250, "Waiting for sign-off."))
    claim = api.get("/api/claims/CLM-1002").json()
    assert claim["status"] == "awaiting_sign_off"
    assert claim["payment"] is None
    assert any("Refused (403)" in s["text"] for s in claim["steps"])


def test_run_needs_a_waiting_claim(api):
    api.post("/api/claims/CLM-1001/start")
    with pytest.raises(Exception, match="409"):
        main.run("CLM-1001", "t3", stub("CLM-1001", 420, "done"))


def test_tools_report_what_the_backend_refuses(api):
    assert main.get_claim.invoke({"claim_id": "CLM-9999"}).startswith("Refused (404)")
    assert main.get_policy.invoke({"policy_id": "POL-9999"}).startswith("Refused (404)")
    refused = main.record_decision.invoke(decision("CLM-1001", 420))
    assert refused == "Refused (409): Claim CLM-1001 is waiting"


def test_steps_shorten_long_tool_results():
    message = ToolMessage(
        content="x" * 1000, name="get_policy_wording", tool_call_id="1"
    )
    [(kind, text)] = main.steps(message)
    assert kind == "tool_result"
    assert len(text) == len("get_policy_wording: ") + main.RESULT_PREVIEW + 1
    assert main.steps(HumanMessage(content="hi")) == []


def test_model_name(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
    monkeypatch.delenv("MODEL_NAME", raising=False)
    assert main.model().model_name == "openai/gpt-6-luna"
    monkeypatch.setenv("MODEL_NAME", "openrouter/free")
    assert main.model().model_name == "openrouter/free"


def fake_run(api, worked):
    def run(claim_id, thread_id):
        worked.append(claim_id)
        api.post(f"/api/claims/{claim_id}/start")
        api.post(
            f"/api/claims/{claim_id}/decision",
            json={**decision(claim_id, 0), "decision": "decline"},
        )

    return run


def test_cli_works_waiting_claims_in_queue_order(api, monkeypatch, capsys):
    worked: list[str] = []
    monkeypatch.setattr(main, "run", fake_run(api, worked))
    api.post("/api/claims/CLM-1002/start")
    cli.work_queue([])
    ids = [c["claim_id"] for c in api.get("/api/claims").json()]
    assert worked == [i for i in ids if i != "CLM-1002"]
    lines = capsys.readouterr().out.splitlines()
    assert lines[0] == "CLM-1001  decline  $0.00  decided"


def test_cli_works_one_claim_and_skips_others(api, monkeypatch, capsys):
    worked: list[str] = []
    monkeypatch.setattr(main, "run", fake_run(api, worked))
    cli.work_queue(["CLM-1003", "CLM-1003", "CLM-9999"])
    assert worked == ["CLM-1003"]
    assert capsys.readouterr().out.splitlines() == [
        "CLM-1003  decline  $0.00  decided",
        "CLM-1003  skipped, already decided",
        "CLM-9999  No claim CLM-9999",
    ]


def test_cli_reports_a_claim_with_no_decision(api, monkeypatch):
    monkeypatch.setattr(main, "run", lambda c, t: api.post(f"/api/claims/{c}/start"))
    assert cli.work("CLM-1004") == "CLM-1004  no decision recorded  in_progress"


def test_module_entry_point(monkeypatch):
    seen: list[list[str]] = []
    monkeypatch.setattr(cli, "work_queue", seen.append)
    monkeypatch.setattr("sys.argv", ["agent", "CLM-1001"])
    runpy.run_module("agent", run_name="__main__")
    assert seen == [["CLM-1001"]]
