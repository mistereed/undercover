import pytest
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage
from sqlalchemy import select

from agent import dispatcher, harness, main, service
from agent.tests.conftest import FlakyModel, StubModel, only_waiting
from agent.tests.test_agent import act, decision, replies, stub, texts, thread_state
from backend import db
from backend.tests.sign_in import as_


def stopped_after_reading_the_claim(claim_id="CLM-1001"):
    """A claim agent stopped by Ctrl-C after its first step."""
    yield act("get_claim", {"claim_id": claim_id}, "1")
    raise KeyboardInterrupt


def finishes_with_a_decline():
    """A claim agent that carries on from the claim it has already read."""
    return StubModel(
        messages=iter(
            [
                act("record_decision", decision("CLM-1001", 0, "decline"), "2"),
                AIMessage(content="CLM-1001 declined."),
            ]
        )
    )


def attempts(claim_id):
    with db.engine().connect() as conn:
        return conn.execute(
            select(db.claims.c.attempts).where(db.claims.c.claim_id == claim_id)
        ).scalar()


def no_model():
    return StubModel(messages=iter([]))


def test_a_claim_stopped_partway_carries_on_in_the_same_thread(api):
    with pytest.raises(KeyboardInterrupt):
        harness.start_one(
            "CLM-1001", StubModel(messages=stopped_after_reading_the_claim())
        )
    stopped = api.get("/api/claims/CLM-1001").json()
    assert stopped["status"] == "in_progress"
    thread_id = stopped["thread_id"]
    assert thread_state("CLM-1001", thread_id).next == ("agent",)

    carried_on = harness.work_claim("CLM-1001", None, finishes_with_a_decline())
    assert carried_on == "CLM-1001  decline  $0.00  decided"
    claim = api.get("/api/claims/CLM-1001").json()
    assert claim["thread_id"] == thread_id
    assert claim["decision"]["decision"] == "decline"
    reads = [t for t in texts(api, "CLM-1001") if t.startswith("get_claim {")]
    assert len(reads) == 1
    messages = thread_state("CLM-1001", thread_id).values["messages"]
    assert [m.type for m in messages] == ["human", "ai", "tool", "ai", "tool", "ai"]
    assert attempts("CLM-1001") == 0


def test_a_claim_that_fails_with_an_error_starts_afresh_in_a_new_thread(api):
    line = harness.start_one("CLM-1001", FlakyModel(messages=iter([]), failures=99))
    assert line.startswith("CLM-1001  put back in the queue to try again")
    first = api.get("/api/claims/CLM-1001").json()
    assert first["status"] == "waiting"
    assert attempts("CLM-1001") == 1
    harness.start_one("CLM-1001", stub("CLM-1001", 420, "Approved."))
    claim = api.get("/api/claims/CLM-1001").json()
    assert claim["status"] == "decided"
    assert claim["thread_id"] != first["thread_id"]
    messages = thread_state("CLM-1001", claim["thread_id"]).values["messages"]
    assert messages[0].content == "Work claim CLM-1001."
    assert len(messages) == len(replies("CLM-1001", 420, "")) + 8


def test_a_claim_signed_off_while_the_agent_was_away_is_paid_by_the_next_dispatch(
    api,
):
    main.start("CLM-1002", "t1", stub("CLM-1002", 1250, "Waiting for sign-off."))
    api.post("/api/claims/CLM-1002/sign-off", headers=as_("Dana"))
    assert api.get("/api/claims/CLM-1002").json()["status"] == "in_progress"
    only_waiting("CLM-1001", "CLM-1002")
    models = {"CLM-1002": no_model(), "CLM-1001": finishes_with_a_decline()}
    lines = dispatcher.dispatch(1, models.get)
    assert lines == [
        "CLM-1002  approve  $1,250.00  decided",
        "CLM-1001  decline  $0.00  decided",
    ]
    payment = api.get("/api/claims/CLM-1002").json()["payment"]
    assert payment["signed_off_by"] == "Dana Whitfield"


def test_the_service_resumes_a_claim_paused_for_sign_off(api, monkeypatch):
    monkeypatch.setattr(service, "claim_model", lambda _: no_model())
    main.start("CLM-1002", "t1", stub("CLM-1002", 1250, "Waiting for sign-off."))
    api.post("/api/claims/CLM-1002/sign-off", headers=as_("Dana"))
    with TestClient(service.app) as agent_service:
        assert agent_service.get("/health").json() == {"status": "ok"}
        response = agent_service.post("/claims/CLM-1002/resume")
    assert response.status_code == 202
    assert response.json() == {"claim_id": "CLM-1002"}
    claim = api.get("/api/claims/CLM-1002").json()
    assert claim["status"] == "decided"
    assert claim["payment"]["signed_off_by"] == "Dana Whitfield"


def test_the_service_leaves_a_claim_that_is_not_paused(api, monkeypatch):
    monkeypatch.setattr(service, "claim_model", lambda _: no_model())
    api.post("/api/claims/CLM-1001/start", json={"thread_id": "t1"})
    with TestClient(service.app) as agent_service:
        assert agent_service.post("/claims/CLM-1001/resume").status_code == 202
        assert agent_service.post("/claims/CLM-1003/resume").status_code == 202
    assert api.get("/api/claims/CLM-1001").json()["status"] == "in_progress"
    assert api.get("/api/claims/CLM-1003").json()["status"] == "waiting"
