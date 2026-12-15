from sqlalchemy import update

from backend import db


def dispatch(claim_ids, n=3):
    return {
        "n": n,
        "model": "openai/gpt-6-luna",
        "reasoning_effort": "low",
        "claim_ids": claim_ids,
    }


def set_status(claim_id, **values):
    with db.engine().begin() as conn:
        conn.execute(
            update(db.claims).where(db.claims.c.claim_id == claim_id).values(**values)
        )


def test_no_dispatch_yet(client):
    response = client.get("/api/dispatches/latest")
    assert response.status_code == 200
    assert response.json() is None


def test_a_dispatch_from_start_to_finish(client):
    run = client.post(
        "/api/runs/dispatches", json=dispatch(["CLM-1002", "CLM-1001"])
    ).json()
    assert run["kind"] == "dispatch"
    assert (run["n"], run["model"], run["reasoning_effort"]) == (
        3,
        "openai/gpt-6-luna",
        "low",
    )
    assert run["status"] == "running"
    assert run["claim_ids"] == ["CLM-1002", "CLM-1001"]
    assert run["finished_at"] is None
    run_id = run["run_id"]
    latest = client.get("/api/dispatches/latest").json()
    assert [c["claim_id"] for c in latest["claims"]] == ["CLM-1002", "CLM-1001"]
    assert latest["claims"][0]["customer_name"] == "Tom Becker"
    finished = client.post(f"/api/runs/{run_id}/finish").json()
    assert finished["status"] == "finished"
    assert finished["finished_at"]
    assert client.post(f"/api/runs/{run_id}/finish").status_code == 409


def test_the_summary_is_built_from_the_records(client):
    run_id = client.post(
        "/api/runs/dispatches",
        json=dispatch(["CLM-1001", "CLM-1002", "CLM-1003", "CLM-1004", "CLM-1005"]),
    ).json()["run_id"]
    set_status("CLM-1001", status="decided", decision="approve", payout=420)
    set_status("CLM-1002", status="awaiting_sign_off", decision="approve", payout=1250)
    set_status("CLM-1003", status="decided", decision="refer", payout=0)
    set_status("CLM-1004", status="needs_handler")
    set_status("CLM-1005", status="in_progress")
    for cost in (0.002, 0.003):
        client.post(
            "/api/claims/CLM-1001/model-calls",
            json={
                "run_id": run_id,
                "input_tokens": 100,
                "output_tokens": 10,
                "cost": cost,
            },
        )
    latest = client.get("/api/dispatches/latest").json()
    assert latest["summary"] == {
        "approved": 2,
        "declined": 0,
        "referred": 1,
        "awaiting_sign_off": [{"claim_id": "CLM-1002", "payout": 1250.0}],
        "left_for_handler": ["CLM-1004"],
        "unfinished": ["CLM-1005"],
    }
    assert latest["model_cost"] == 0.005
    assert latest["seconds"] >= 0


def test_a_dispatch_needs_known_claims_and_n_from_1_to_25(client):
    assert (
        client.post("/api/runs/dispatches", json=dispatch(["CLM-9999"])).status_code
        == 404
    )
    for n in (0, 26):
        assert (
            client.post("/api/runs/dispatches", json=dispatch([], n=n)).status_code
            == 422
        )


def test_finishing_an_unknown_run_is_refused(client):
    assert client.post("/api/runs/99/finish").status_code == 404


def test_the_instructions_are_the_claim_agents_only(client):
    assert list(client.get("/api/instructions").json()) == ["claim"]
