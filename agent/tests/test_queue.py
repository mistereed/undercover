import runpy
from itertools import count

import pytest
from langchain_core.messages import AIMessage

from agent import cli, queue
from agent.tests.conftest import FlakyModel, StubModel

ids = count()


def act(name, **args):
    """The queue agent calls one tool."""
    return AIMessage(
        content="", tool_calls=[{"name": name, "args": args, "id": f"q{next(ids)}"}]
    )


def todos(*items):
    return act("write_todos", todos=[{"text": t, "status": s} for t, s in items])


def finish(summary):
    return AIMessage(content=summary)


def queue_model(*replies):
    return StubModel(messages=iter(replies))


def declines(claim_id):
    """A claim agent that reads the claim and declines it."""
    decision = {
        "claim_id": claim_id,
        "decision": "decline",
        "payout": 0,
        "reason": "The loss is excluded.",
        "policy_section": "9. General exclusions",
    }
    return StubModel(
        messages=iter(
            [
                act("get_claim", claim_id=claim_id),
                act("record_decision", **decision),
                finish(f"{claim_id} declined, $0.00."),
            ]
        )
    )


def fails():
    """A claim agent whose model fails every time."""
    return FlakyModel(messages=iter([]), failures=99)


def claim_models(**scripts):
    """Give each claim's agents their models in turn, such as CLM_1001=[fails()]."""
    lined_up = {k.replace("_", "-"): list(v) for k, v in scripts.items()}
    return lambda claim_id: lined_up[claim_id].pop(0)


def status(api, claim_id):
    return api.get(f"/api/claims/{claim_id}").json()["status"]


def test_a_run_keeps_its_to_do_list_and_summary(api, capsys):
    summary = queue.run_queue(
        2,
        queue_model(
            act("list_waiting_claims"),
            todos(("CLM-1001", "to_do"), ("CLM-1002", "to_do")),
            todos(("CLM-1001", "in_progress"), ("CLM-1002", "to_do")),
            act("work_claim", claim_id="CLM-1001"),
            todos(("CLM-1001", "done"), ("CLM-1002", "in_progress")),
            act("work_claim", claim_id="CLM-1002"),
            todos(("CLM-1001", "done"), ("CLM-1002", "done")),
            finish("Worked 2 claims: 2 declined."),
        ),
        claim_models(CLM_1001=[declines("CLM-1001")], CLM_1002=[declines("CLM-1002")]),
    )
    assert summary == "Worked 2 claims: 2 declined."
    run = api.get("/api/runs/latest").json()
    assert run["cap"] == 2
    assert run["todos"] == [
        {"text": "CLM-1001", "status": "done"},
        {"text": "CLM-1002", "status": "done"},
    ]
    assert run["summary"] == summary
    assert run["finished_at"]
    assert status(api, "CLM-1001") == status(api, "CLM-1002") == "decided"
    assert status(api, "CLM-1003") == "waiting"
    steps = api.get("/api/claims/CLM-1001").json()["steps"]
    assert steps[0]["text"] == 'get_claim {"claim_id": "CLM-1001"}'
    assert capsys.readouterr().out.splitlines() == [
        "CLM-1001  decline  $0.00  decided",
        "CLM-1002  decline  $0.00  decided",
    ]


def test_a_run_never_starts_more_claims_than_its_cap(api):
    started = []

    def model_for(claim_id):
        started.append(claim_id)
        return declines(claim_id)

    queue.run_queue(
        2,
        queue_model(
            act("work_claim", claim_id="CLM-1001"),
            act("work_claim", claim_id="CLM-1002"),
            act("work_claim", claim_id="CLM-1003"),
            finish("Worked 2 claims."),
        ),
        model_for,
    )
    assert started == ["CLM-1001", "CLM-1002"]
    assert status(api, "CLM-1003") == "waiting"
    assert api.get("/api/claims/CLM-1003").json()["steps"] == []


def test_a_failed_claim_does_not_stop_the_run(api):
    queue.run_queue(
        2,
        queue_model(
            act("work_claim", claim_id="CLM-1001"),
            act("work_claim", claim_id="CLM-1002"),
            finish("1 declined, 1 put back."),
            act("work_claim", claim_id="CLM-1001"),
            finish("2 declined."),
        ),
        claim_models(
            CLM_1001=[fails(), declines("CLM-1001")],
            CLM_1002=[declines("CLM-1002")],
        ),
    )
    assert status(api, "CLM-1002") == "decided"


def test_a_claim_that_fails_once_goes_back_and_is_tried_again(api, capsys):
    summary = queue.run_queue(
        1,
        queue_model(
            act("work_claim", claim_id="CLM-1001"),
            act("list_waiting_claims"),
            act("work_claim", claim_id="CLM-1001"),
            finish("1 declined after a retry."),
        ),
        claim_models(CLM_1001=[fails(), declines("CLM-1001")]),
    )
    assert summary == "1 declined after a retry."
    claim = api.get("/api/claims/CLM-1001").json()
    assert claim["status"] == "decided"
    assert claim["steps"][0]["text"].startswith(
        "Put back in the queue to try again. What went wrong: TimeoutError"
    )
    out = capsys.readouterr().out.splitlines()
    assert out[0].startswith("CLM-1001  put back in the queue to try again: Timeout")
    assert out[1] == "CLM-1001  decline  $0.00  decided"


def test_a_claim_that_fails_twice_is_left_for_a_handler(api):
    queue.run_queue(
        1,
        queue_model(
            act("work_claim", claim_id="CLM-1001"),
            act("work_claim", claim_id="CLM-1001"),
            todos(("CLM-1001", "left_for_handler")),
            act("work_claim", claim_id="CLM-1001"),
            finish("1 claim left for a handler."),
        ),
        claim_models(CLM_1001=[fails(), fails()]),
    )
    assert status(api, "CLM-1001") == "needs_handler"
    run = api.get("/api/runs/latest").json()
    assert run["todos"] == [{"text": "CLM-1001", "status": "left_for_handler"}]


def test_the_run_is_sent_back_for_a_missed_claim(api):
    summary = queue.run_queue(
        2,
        queue_model(
            act("work_claim", claim_id="CLM-1001"),
            finish("Done too soon."),
            act("work_claim", claim_id="CLM-1002"),
            finish("2 declined."),
        ),
        claim_models(CLM_1001=[declines("CLM-1001")], CLM_1002=[declines("CLM-1002")]),
    )
    assert summary == "2 declined."
    assert status(api, "CLM-1002") == "decided"


def test_the_run_is_not_sent_back_once_its_cap_is_reached(api):
    summary = queue.run_queue(
        1,
        queue_model(act("work_claim", claim_id="CLM-1001"), finish("1 declined.")),
        claim_models(CLM_1001=[declines("CLM-1001")]),
    )
    assert summary == "1 declined."


def test_the_run_is_sent_back_at_most_twice(api):
    summary = queue.run_queue(
        1, queue_model(finish("One."), finish("Two."), finish("Three."))
    )
    assert summary == "Three."
    assert status(api, "CLM-1001") == "waiting"


def test_a_run_whose_model_fails_still_finishes(api):
    summary = queue.run_queue(3, fails())
    assert summary.startswith("The run stopped early: TimeoutError")
    assert api.get("/api/runs/latest").json()["finished_at"]


def test_work_claim_refuses_a_claim_that_is_not_waiting(api):
    run = queue.QueueRun(run_id=1, cap=1)
    tools = {t.name: t for t in queue.queue_tools(run)}
    api.post("/api/claims/CLM-1001/start", json={"thread_id": "t0"})
    assert tools["work_claim"].invoke({"claim_id": "CLM-1001"}) == (
        "Refused: CLM-1001 is in_progress, not waiting."
    )
    assert tools["work_claim"].invoke({"claim_id": "CLM-9999"}) == (
        "Refused (404): No claim CLM-9999"
    )
    listed = tools["list_waiting_claims"].invoke({})
    assert listed.splitlines()[0] == (
        "CLM-1002  Tom Becker, baggage, submitted 2026-07-20, $1,150.00"
    )
    assert listed.endswith(
        "This run may start 1 more new claims."
        " Claims put back to try again don't count."
    )


def test_a_claim_agent_that_stops_without_a_decision_is_released(api):
    stops = StubModel(
        messages=iter([act("get_claim", claim_id="CLM-1001"), finish("Not sure.")])
    )
    result = queue.work_one("CLM-1001", stops)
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
    result = queue.work_one("CLM-1002", model)
    assert result.startswith("CLM-1002  approve  $1,100.00  awaiting_sign_off  (")
    assert status(api, "CLM-1002") == "awaiting_sign_off"


def test_cli_caps_the_run(api, monkeypatch, capsys):
    caps = []
    monkeypatch.setattr(cli, "run_queue", lambda cap: caps.append(cap) or "Done.")
    cli.run(["--cap", "5"])
    cli.run([])
    assert caps == [5, 25]
    assert capsys.readouterr().out.splitlines() == [
        "Running the queue, capped at 5 claims.",
        "Done.",
        "Running the queue, capped at 25 claims.",
        "Done.",
    ]


def test_cli_with_no_claims_waiting(api, monkeypatch, capsys):
    monkeypatch.setattr(cli, "waiting_claims", list)
    cli.run([])
    assert capsys.readouterr().out == "No claims are waiting.\n"


def test_cli_works_named_claims_and_skips_others(api, monkeypatch, capsys):
    monkeypatch.setattr(cli, "work_one", lambda c: queue.work_one(c, declines(c)))
    cli.run(["CLM-1003", "CLM-1003", "CLM-9999"])
    assert capsys.readouterr().out.splitlines() == [
        "CLM-1003  decline  $0.00  decided",
        "CLM-1003  skipped, already decided",
        "CLM-9999  No claim CLM-9999",
    ]


def test_line_for_a_claim_with_no_decision():
    claim = {"claim_id": "CLM-1004", "decision": None, "status": "in_progress"}
    assert queue.line(claim) == "CLM-1004  no decision recorded  in_progress"


def test_module_entry_point(monkeypatch):
    seen: list[list[str]] = []
    monkeypatch.setattr(cli, "run", seen.append)
    monkeypatch.setattr("dotenv.load_dotenv", lambda **_: None)
    monkeypatch.setattr("sys.argv", ["agent", "--cap", "5"])
    runpy.run_module("agent", run_name="__main__")
    assert seen == [["--cap", "5"]]


@pytest.fixture(autouse=True)
def _no_model_key(monkeypatch):
    """Tests never reach a real model: a missing key fails loudly."""
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
