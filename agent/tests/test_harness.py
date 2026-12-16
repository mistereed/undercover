import runpy

import pytest
from langchain_core.messages import AIMessage

from agent import cli, harness
from agent.tests.conftest import FlakyModel, StubModel, call


def act(name, **args):
    return AIMessage(content="", tool_calls=[call(name, args, f"{name}-1")])


def decline_replies(claim_id):
    """A claim agent's replies: read the claim, decline it and sum up."""
    decision = {
        "claim_id": claim_id,
        "decision": "decline",
        "payout": 0,
        "reason": "The loss is excluded.",
        "policy_section": "9. General exclusions",
    }
    return [
        act("get_claim", claim_id=claim_id),
        act("record_decision", **decision),
        AIMessage(content=f"{claim_id} declined, $0.00."),
    ]


def declines(claim_id):
    """A claim agent that reads the claim and declines it."""
    return StubModel(messages=iter(decline_replies(claim_id)))


def status(api, claim_id):
    return api.get(f"/api/claims/{claim_id}").json()["status"]


def test_work_claim_starts_a_waiting_claim(api):
    assert (
        harness.work_claim("CLM-1001", None, declines("CLM-1001"))
        == "CLM-1001  decline  $0.00  decided"
    )


def test_work_claim_skips_a_claim_that_is_finished(api):
    harness.work_claim("CLM-1001", None, declines("CLM-1001"))
    assert (
        harness.work_claim("CLM-1001", None, declines("CLM-1001"))
        == "CLM-1001  skipped, already decided"
    )


def test_a_claim_agent_that_stops_without_a_decision_is_released(api):
    stops = StubModel(
        messages=iter(
            [act("get_claim", claim_id="CLM-1001"), AIMessage(content="Not sure.")]
        )
    )
    result = harness.start_one("CLM-1001", stops)
    assert result == (
        "CLM-1001  put back in the queue to try again:"
        " The claim agent finished without a decision."
    )
    assert status(api, "CLM-1001") == "waiting"


def test_a_failure_after_an_approval_over_the_limit_waits_for_sign_off(api):
    approval = {
        "claim_id": "CLM-1002",
        "decision": "approve",
        "payout": 1100,
        "reason": "The bag is covered.",
        "policy_section": "5. Baggage and Personal Effects",
    }
    model = FlakyModel(messages=iter([act("record_decision", **approval)]), failures=0)
    result = harness.start_one("CLM-1002", model)
    assert result.startswith("CLM-1002  approve  $1,100.00  awaiting_sign_off  (")
    assert status(api, "CLM-1002") == "awaiting_sign_off"


def test_line_for_a_claim_with_no_decision():
    claim = {"claim_id": "CLM-1004", "decision": None, "status": "in_progress"}
    assert harness.line(claim) == "CLM-1004  no decision recorded  in_progress"


def test_cli_works_named_claims_with_no_run(api, monkeypatch, capsys):
    monkeypatch.setattr(cli.main, "model", lambda _: declines("CLM-1003"))
    cli.run(["CLM-1003", "CLM-1003", "CLM-9999"])
    assert capsys.readouterr().out.splitlines() == [
        "CLM-1003  decline  $0.00  decided",
        "CLM-1003  skipped, already decided",
        "CLM-9999  No claim CLM-9999",
    ]


def test_cli_with_no_claim_says_how_to_use_it(capsys):
    with pytest.raises(SystemExit):
        cli.run([])
    assert "usage: uv run -m agent [-h] claim_ids" in capsys.readouterr().err


def test_module_entry_point(monkeypatch):
    seen: list[list[str]] = []
    monkeypatch.setattr(cli, "run", seen.append)
    monkeypatch.setattr("dotenv.load_dotenv", lambda **_: None)
    monkeypatch.setattr("sys.argv", ["agent", "CLM-1001"])
    runpy.run_module("agent", run_name="__main__")
    assert seen == [["CLM-1001"]]


@pytest.fixture(autouse=True)
def _no_model_key(monkeypatch):
    """Tests never reach a real model: a missing key fails loudly."""
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
