import pytest
from sqlalchemy import select

from backend import db, main
from backend.tests.sign_in import as_


def start(client, claim_id="CLM-1001", thread_id="thread-1"):
    return client.post(f"/api/claims/{claim_id}/start", json={"thread_id": thread_id})


def decide(client, decision="approve", payout=420.0, claim_id="CLM-1001"):
    return client.post(
        f"/api/claims/{claim_id}/decision",
        json={
            "decision": decision,
            "payout": payout,
            "reason": "The delay is covered.",
            "policy_section": "3. Trip Delay",
        },
    )


def pay(client, amount, claim_id="CLM-1001"):
    return client.post(f"/api/claims/{claim_id}/payment", json={"amount": amount})


def sign_off(client, name="Dana", claim_id="CLM-1001"):
    return client.post(f"/api/claims/{claim_id}/sign-off", headers=as_(name))


def test_start_puts_a_waiting_claim_in_progress_in_a_thread(client):
    assert client.get("/api/claims/CLM-1001").json()["thread_id"] is None
    claim = start(client, thread_id="CLM-1001-1a2b3c4d").json()
    assert claim["status"] == "in_progress"
    assert claim["thread_id"] == "CLM-1001-1a2b3c4d"
    assert start(client).status_code == 409
    assert start(client, "CLM-9999").status_code == 404


def test_steps_need_a_started_claim(client):
    step = {"kind": "tool_call", "text": "get_claim(CLM-1001)"}
    assert client.post("/api/claims/CLM-1001/steps", json=step).status_code == 409
    start(client)
    assert client.post("/api/claims/CLM-1001/steps", json=step).status_code == 200
    steps = client.get("/api/claims/CLM-1001").json()["steps"]
    assert [(s["kind"], s["text"]) for s in steps] == [
        ("tool_call", "get_claim(CLM-1001)")
    ]


def test_bad_step_is_rejected(client):
    start(client)
    step = {"kind": "thinking", "text": "hmm"}
    assert client.post("/api/claims/CLM-1001/steps", json=step).status_code == 422


@pytest.mark.parametrize("decision", ["decline", "refer"])
def test_decline_or_refer_is_decided_at_once(client, decision):
    start(client)
    claim = decide(client, decision, 0).json()
    assert claim["status"] == "decided"
    assert claim["decision"]["decision"] == decision
    assert claim["decision"]["decided_at"]
    assert claim["payment"] is None


def test_decline_with_a_payout_is_rejected(client):
    start(client)
    assert decide(client, "decline", 50).status_code == 422


def test_decision_needs_a_claim_in_progress(client):
    assert decide(client).status_code == 409
    start(client)
    decide(client)
    assert decide(client, payout=400).status_code == 409
    assert decide(client, "refer", 0).status_code == 409


def test_a_repeated_decision_counts_as_done(client):
    start(client)
    decide(client)
    repeat = decide(client)
    assert repeat.status_code == 200
    assert repeat.json()["decision"]["payout"] == 420.0
    start(client, "CLM-1002")
    decide(client, "decline", 0, claim_id="CLM-1002")
    again = decide(client, "decline", 0, claim_id="CLM-1002")
    assert again.status_code == 200
    assert again.json()["status"] == "decided"
    assert decide(client, "refer", 0, claim_id="CLM-1002").status_code == 409


def test_approval_under_the_limit_is_paid_by_the_agent(client):
    start(client)
    claim = decide(client, payout=420.004).json()
    assert claim["status"] == "in_progress"
    assert claim["decision"]["payout"] == 420.0
    claim = pay(client, 420).json()
    assert claim["status"] == "decided"
    assert claim["payment"]["amount"] == 420.0
    assert claim["payment"]["signed_off_by"] is None


def test_payment_at_the_limit_needs_no_sign_off(client):
    start(client)
    decide(client, payout=1000)
    assert pay(client, 1000).json()["status"] == "decided"


def test_payment_must_match_the_approval(client):
    start(client)
    decide(client)
    response = pay(client, 400)
    assert response.status_code == 409
    assert "$420.00" in response.json()["detail"]


def test_a_repeated_payment_counts_as_done_and_is_made_once(client):
    start(client)
    decide(client)
    pay(client, 420)
    repeat = pay(client, 420)
    assert repeat.status_code == 200
    assert repeat.json()["payment"]["amount"] == 420.0
    response = pay(client, 400)
    assert response.status_code == 409
    assert "already paid $420.00" in response.json()["detail"]


def test_payment_needs_an_approval(client):
    assert pay(client, 100).status_code == 409
    start(client)
    assert pay(client, 100).status_code == 409


def test_payment_over_the_limit_is_refused_without_a_sign_off(client):
    assert pay(client, 1250).status_code == 403
    start(client)
    claim = decide(client, payout=1250).json()
    assert claim["status"] == "awaiting_sign_off"
    response = pay(client, 1250)
    assert response.status_code == 403
    assert "sign-off" in response.json()["detail"]
    assert pay(client, 500).status_code == 403
    assert client.get("/api/claims/CLM-1001").json()["payment"] is None


def test_sign_off_records_the_handler_and_puts_the_claim_back_in_progress(client):
    start(client)
    decide(client, payout=1250)
    claim = sign_off(client).json()
    assert claim["status"] == "in_progress"
    assert claim["sign_off"]["signed_off_by"] == "Dana Whitfield"
    assert claim["sign_off"]["signed_off_at"]
    assert claim["payment"] is None
    assert claim["steps"][-1]["text"] == (
        "Signed off by Dana Whitfield. The agent pays it next."
    )
    assert sign_off(client).status_code == 409


def test_after_a_sign_off_the_payout_over_the_limit_is_paid(client):
    start(client)
    decide(client, payout=1250)
    sign_off(client)
    assert pay(client, 1200).status_code == 409
    claim = pay(client, 1250).json()
    assert claim["status"] == "decided"
    assert claim["payment"]["amount"] == 1250.0
    assert claim["payment"]["signed_off_by"] == "Dana Whitfield"
    assert claim["payment"]["signed_off_at"] == claim["sign_off"]["signed_off_at"]


def test_sign_off_needs_a_claim_awaiting_it(client):
    assert sign_off(client).status_code == 409
    start(client)
    decide(client)
    assert sign_off(client).status_code == 409


@pytest.mark.parametrize("name", ["Marcus", "Priya"])
def test_sign_off_needs_a_handler_who_can(client, name):
    start(client)
    decide(client, payout=1250)
    before = client.get("/api/claims/CLM-1001").json()
    refused = sign_off(client, name)
    assert refused.status_code == 403
    assert refused.json()["detail"].endswith("can't sign off payouts over the limit")
    assert client.get("/api/claims/CLM-1001").json() == before


def test_a_sign_off_tells_the_agent_once_it_is_saved(client, monkeypatch):
    told = []

    def agent_service(url, **_):
        with db.engine().connect() as conn:
            status = conn.execute(
                select(db.claims.c.status).where(db.claims.c.claim_id == "CLM-1001")
            ).scalar()
        told.append((url, status))

    monkeypatch.setenv("UNDERCOVER_AGENT", "http://127.0.0.1:8003")
    monkeypatch.setattr(main.agent_service.httpx, "post", agent_service)
    start(client)
    decide(client, payout=1250)
    sign_off(client)
    assert told == [("http://127.0.0.1:8003/claims/CLM-1001/resume", "in_progress")]


def test_a_sign_off_stands_when_the_agent_cannot_be_reached(client, monkeypatch):
    monkeypatch.setenv("UNDERCOVER_AGENT", "http://127.0.0.1:9")
    start(client)
    decide(client, payout=1250)
    assert sign_off(client).status_code == 200
    claim = client.get("/api/claims/CLM-1001").json()
    assert claim["sign_off"]["signed_off_by"] == "Dana Whitfield"
