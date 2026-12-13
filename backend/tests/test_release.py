from backend.tests.test_claims import decide, pay, start


def release(client, claim_id="CLM-1001", reason="The model timed out."):
    return client.post(f"/api/claims/{claim_id}/release", json={"reason": reason})


def test_a_first_failure_puts_the_claim_back_in_the_queue(client):
    start(client)
    claim = release(client).json()
    assert claim["status"] == "waiting"
    assert claim["steps"][-1]["text"] == (
        "Put back in the queue to try again. What went wrong: The model timed out."
    )
    summary = client.get("/api/claims").json()[0]
    assert summary["status"] == "waiting"


def test_a_second_failure_leaves_the_claim_for_a_handler(client):
    start(client)
    release(client)
    start(client)
    claim = release(client, reason="The provider returned an error.").json()
    assert claim["status"] == "needs_handler"
    assert [s["text"] for s in claim["steps"]] == [
        "Put back in the queue to try again. What went wrong: The model timed out.",
        "Left for a handler after 2 tries. What went wrong:"
        " The provider returned an error.",
    ]
    assert start(client).status_code == 409


def test_an_unpaid_approval_goes_to_a_handler_to_check_and_sign_off(client):
    start(client)
    decide(client)
    claim = release(client).json()
    assert claim["status"] == "awaiting_sign_off"
    assert claim["decision"]["payout"] == 420.0
    assert claim["steps"][-1]["text"].startswith(
        "Left for a handler to check and sign off"
    )


def test_only_a_claim_in_progress_can_be_released(client):
    assert release(client).status_code == 409
    start(client)
    decide(client, "decline", 0)
    assert release(client).status_code == 409
    assert release(client, "CLM-9999").status_code == 404
    start(client, "CLM-1002")
    assert release(client, "CLM-1002", "").status_code == 422


def test_a_released_claim_is_never_decided_or_paid_twice(client):
    start(client)
    release(client)
    start(client)
    decide(client)
    pay(client, 420)
    assert decide(client, payout=400).status_code == 409
    assert pay(client, 400).status_code == 409
    assert decide(client).status_code == 200
    assert pay(client, 420).status_code == 200
    assert release(client).status_code == 409
    claim = client.get("/api/claims/CLM-1001").json()
    assert claim["status"] == "decided"
    assert claim["payment"]["amount"] == 420.0
