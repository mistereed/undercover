import time

from fastapi.testclient import TestClient
from sqlalchemy import update

from agent import service
from agent.tests.conftest import only_waiting
from agent.tests.test_harness import declines
from backend import db

DISPATCH = {"n": 1, "model": "stub", "reasoning_effort": "none", "claim_ids": []}


def test_a_start_answers_at_once_and_the_dispatch_works_the_claims(api, monkeypatch):
    only_waiting("CLM-1001", "CLM-1002")
    monkeypatch.setattr(service, "claim_model", declines)
    with TestClient(service.app) as agent_service:
        response = agent_service.post("/dispatches", json={"n": 2})
    assert response.status_code == 202
    assert response.json() == {"n": 2}
    latest = api.get("/api/dispatches/latest").json()
    assert latest["run"]["n"] == 2
    assert latest["run"]["status"] == "finished"
    assert latest["summary"]["declined"] == 2
    assert service.running.acquire(blocking=False)
    service.running.release()


def test_a_second_start_is_refused_while_a_run_is_going(api):
    service.running.acquire()
    try:
        with TestClient(service.app) as agent_service:
            response = agent_service.post("/dispatches", json={"n": 3})
    finally:
        service.running.release()
    assert response.status_code == 409
    assert (
        response.json()["detail"] == "A dispatch or an evaluation is already running."
    )


def test_n_must_be_from_1_to_25(api):
    with TestClient(service.app) as agent_service:
        for n in (0, 26):
            assert agent_service.post("/dispatches", json={"n": n}).status_code == 422


def test_starting_the_service_marks_a_run_left_running_as_stopped(api):
    run_id = api.post("/api/runs/dispatches", json=DISPATCH).json()["run_id"]
    with db.engine().begin() as conn:
        conn.execute(
            update(db.runs)
            .where(db.runs.c.run_id == run_id)
            .values(started_at="2026-12-15T09:00:00+00:00")
        )
    with TestClient(service.app):
        for _ in range(50):
            if api.get("/api/dispatches/latest").json()["run"]["status"] != "running":
                break
            time.sleep(0.05)
    assert api.get("/api/dispatches/latest").json()["run"]["status"] == "stopped"
