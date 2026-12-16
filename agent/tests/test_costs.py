from datetime import datetime

import pytest
from langchain_core.messages import AIMessage
from sqlalchemy import select

from agent import main
from agent.tests.conftest import StubModel
from agent.tests.test_agent import act, decision, stub
from backend import db
from backend.tests.sign_in import as_

DISPATCH = {"n": 1, "model": "stub", "reasoning_effort": "none", "claim_ids": []}


def priced(message, input_tokens, output_tokens, cost):
    """A model reply with the usage and cost OpenRouter reports."""
    message.usage_metadata = {
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "total_tokens": input_tokens + output_tokens,
    }
    message.response_metadata = {"token_usage": {"cost": cost}}
    return message


def rows(table, claim_id):
    with db.engine().connect() as conn:
        query = select(table).where(table.c.claim_id == claim_id)
        return [dict(r) for r in conn.execute(query).mappings()]


def a_run(api):
    return api.post("/api/runs/dispatches", json=DISPATCH).json()["run_id"]


def test_each_model_call_is_recorded_with_its_tokens_cost_and_run(api):
    run_id = a_run(api)
    script = [
        priced(
            act("record_decision", decision("CLM-1001", 0, "decline"), "1"),
            900,
            40,
            0.0021,
        ),
        priced(AIMessage(content="CLM-1001 declined."), 950, 10, 0.0019),
    ]
    main.run("CLM-1001", "t1", StubModel(messages=iter(script)), run_id=run_id)
    calls = rows(db.model_calls, "CLM-1001")
    assert [
        (c["run_id"], c["input_tokens"], c["output_tokens"], c["cost"]) for c in calls
    ] == [
        (run_id, 900, 40, 0.0021),
        (run_id, 950, 10, 0.0019),
    ]


def test_a_reply_with_no_usage_is_recorded_at_no_cost(api):
    main.run("CLM-1001", "t1", stub("CLM-1001", 420, "Approved."))
    calls = rows(db.model_calls, "CLM-1001")
    assert len(calls) == 5
    assert {(c["run_id"], c["input_tokens"], c["cost"]) for c in calls} == {
        (None, 0, 0.0)
    }


def test_the_wait_for_a_sign_off_is_not_counted_as_work(api):
    main.run("CLM-1002", "t2", stub("CLM-1002", 1250, "Waiting for sign-off."))
    paused_at = datetime.now().astimezone()
    api.post("/api/claims/CLM-1002/sign-off", headers=as_("Dana"))
    main.carry_on("CLM-1002", StubModel(messages=iter([])))
    before, after = rows(db.claim_work, "CLM-1002")
    assert datetime.fromisoformat(before["started_at"]) < paused_at
    assert datetime.fromisoformat(after["started_at"]) > paused_at
    ended = datetime.fromisoformat(before["started_at"]).timestamp() + before["seconds"]
    assert ended <= paused_at.timestamp()


def test_a_failed_attempt_still_records_its_work_and_calls(api):
    run_id = a_run(api)

    def reads_the_claim_then_breaks():
        yield priced(act("get_claim", {"claim_id": "CLM-1001"}, "1"), 500, 20, 0.001)
        raise ValueError("The model broke.")

    with pytest.raises(Exception, match="model broke|StopIteration"):
        main.run(
            "CLM-1001",
            "t3",
            StubModel(messages=reads_the_claim_then_breaks()),
            run_id=run_id,
        )
    [work] = rows(db.claim_work, "CLM-1001")
    assert work["run_id"] == run_id
    assert work["seconds"] >= 0
    [call] = rows(db.model_calls, "CLM-1001")
    assert call["cost"] == 0.001
