import pytest
from sqlalchemy import update

from backend import db


def start(client, claim_id="CLM-1001"):
    return client.post(f"/api/claims/{claim_id}/start")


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


def sign_off(client, handler_id="HND-01", claim_id="CLM-1001"):
    return client.post(
        f"/api/claims/{claim_id}/sign-off", json={"handler_id": handler_id}
    )


def test_start_puts_a_waiting_claim_in_progress(client):
    assert start(client).json()["status"] == "in_progress"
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
    assert decide(client).status_code == 409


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


def test_payment_is_made_once(client):
    start(client)
    decide(client)
    pay(client, 420)
    assert pay(client, 420).status_code == 409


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


def test_sign_off_pays_the_approved_payout(client):
    start(client)
    decide(client, payout=1250)
    claim = sign_off(client).json()
    assert claim["status"] == "decided"
    assert claim["payment"]["amount"] == 1250.0
    assert claim["payment"]["signed_off_by"] == "Dana Whitfield"
    assert claim["payment"]["signed_off_at"]
    assert sign_off(client).status_code == 409


def test_sign_off_needs_a_claim_awaiting_it(client):
    assert sign_off(client).status_code == 409
    start(client)
    decide(client)
    assert sign_off(client).status_code == 409


def test_sign_off_needs_a_handler_who_can(client):
    start(client)
    decide(client, payout=1250)
    assert sign_off(client, "HND-99").status_code == 404
    with db.engine().begin() as conn:
        conn.execute(update(db.handlers).values(can_approve_over_limit=False))
    assert sign_off(client, "HND-02").status_code == 403
