CALL = {"run_id": None, "input_tokens": 900, "output_tokens": 40, "cost": 0.002}
WORK = {
    "run_id": None,
    "started_at": "2026-12-15T10:00:00.123456+00:00",
    "seconds": 12.5,
}

DISPATCH = {"n": 1, "model": "stub", "reasoning_effort": "none", "claim_ids": []}


def test_a_model_call_and_a_stretch_of_work_with_no_run_are_recorded(client):
    assert client.post("/api/claims/CLM-1001/model-calls", json=CALL).json() == CALL
    assert client.post("/api/claims/CLM-1001/work", json=WORK).json() == WORK


def test_they_are_recorded_with_a_run(client):
    run_id = client.post("/api/runs/dispatches", json=DISPATCH).json()["run_id"]
    call = {**CALL, "run_id": run_id}
    assert client.post("/api/claims/CLM-1001/model-calls", json=call).status_code == 200


def test_an_unknown_claim_or_run_is_refused(client):
    assert client.post("/api/claims/CLM-9999/model-calls", json=CALL).status_code == 404
    assert client.post("/api/claims/CLM-9999/work", json=WORK).status_code == 404
    missing_run = {**WORK, "run_id": 99}
    response = client.post("/api/claims/CLM-1001/work", json=missing_run)
    assert response.status_code == 404
    assert response.json()["detail"] == "No run 99"


def test_the_run_must_be_given_even_when_there_is_none(client):
    no_run = {k: v for k, v in CALL.items() if k != "run_id"}
    assert (
        client.post("/api/claims/CLM-1001/model-calls", json=no_run).status_code == 422
    )
    negative = {**CALL, "cost": -1}
    assert (
        client.post("/api/claims/CLM-1001/model-calls", json=negative).status_code
        == 422
    )
