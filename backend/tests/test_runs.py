import httpx
from sqlalchemy import update

from backend import agent_service as agent_service_module
from backend import db
from backend.tests.sign_in import as_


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


def test_runs_left_running_before_a_time_are_stopped(client):
    early = client.post("/api/runs/dispatches", json=dispatch([])).json()["run_id"]
    with db.engine().begin() as conn:
        conn.execute(
            update(db.runs)
            .where(db.runs.c.run_id == early)
            .values(started_at="2026-12-15T09:00:00+00:00")
        )
    late = client.post("/api/runs/dispatches", json=dispatch([])).json()["run_id"]
    stopped = client.post(
        "/api/runs/stop", json={"started_before": "2026-12-15T10:00:00+00:00"}
    ).json()
    assert stopped == [early]
    assert client.post(f"/api/runs/{early}/finish").status_code == 409
    assert client.post(f"/api/runs/{late}/finish").status_code == 200


def test_a_start_passes_n_to_the_agents_service(client, monkeypatch):
    sent = []

    def agent_service(url, json, **_):
        sent.append((url, json))
        return httpx.Response(202, json={"n": json["n"]})

    monkeypatch.setenv("UNDERCOVER_AGENT", "http://127.0.0.1:8003")
    monkeypatch.setattr(agent_service_module.httpx, "post", agent_service)
    response = client.post("/api/dispatches", json={"n": 7}, headers=as_("Marcus"))
    assert response.status_code == 202
    assert response.json() == {"n": 7}
    assert sent == [("http://127.0.0.1:8003/dispatches", {"n": 7})]


def test_a_start_passes_on_the_services_refusal(client, monkeypatch):
    def busy(url, json, **_):
        return httpx.Response(409, json={"detail": "A dispatch is already running."})

    monkeypatch.setattr(agent_service_module.httpx, "post", busy)
    response = client.post("/api/dispatches", json={"n": 3}, headers=as_("Marcus"))
    assert response.status_code == 409
    assert response.json()["detail"] == "A dispatch is already running."


def test_a_start_says_when_the_service_is_not_running(client):
    response = client.post("/api/dispatches", json={"n": 3}, headers=as_("Marcus"))
    assert response.status_code == 503
    assert response.json()["detail"] == (
        "The agent's service isn't running. Start it with npm run dev."
    )


def test_a_start_needs_n_from_1_to_25(client):
    for n in (0, 26):
        assert (
            client.post(
                "/api/dispatches", json={"n": n}, headers=as_("Marcus")
            ).status_code
            == 422
        )
