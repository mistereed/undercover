import pytest
from fastapi.testclient import TestClient

from agent import dispatcher, graph, harness, main, service
from agent.tests.conftest import StubModel
from agent.tests.test_agent import stub
from agent.tests.test_durable import stopped_after_reading_the_claim
from agent.tests.test_harness import declines
from backend.tests.sign_in import as_

TINY = ("CLM-1007", "CLM-1015", "CLM-1017", "CLM-1020", "CLM-1021")


def queue(api):
    return [(c["claim_id"], c["status"]) for c in api.get("/api/claims").json()]


def saved_steps(thread_id):
    return list(graph.memory().list(main.thread(thread_id)))


def test_an_evaluation_works_its_copies_and_leaves_the_queue_as_it_was(api):
    before = queue(api)
    lines = dispatcher.evaluate("evaluation", True, 5, declines)
    evaluation = api.get("/api/evaluations").json()[0]
    run = evaluation["run"]
    copies = [f"{claim_id}-E{run['run_id']}" for claim_id in TINY]
    assert sorted(lines) == [f"{c}  decline  $0.00  decided" for c in copies]
    assert (run["kind"], run["status"], run["n"]) == ("evaluation", "finished", 5)
    assert run["claim_ids"] == copies
    # The handler declined only CLM-1015 of the five.
    assert evaluation["measures"]["decision_accuracy"] == 0.2
    assert queue(api) == before


def test_a_held_approval_in_an_evaluation_counts_as_finished_and_is_cleared(api):
    def approves_over_the_limit(claim_id):
        if claim_id.startswith("CLM-1021-"):
            return stub(claim_id, 1250, "Waiting for sign-off.")
        return declines(claim_id)

    dispatcher.evaluate("evaluation", True, 5, approves_over_the_limit)
    detail = api.get("/api/evaluations").json()[0]
    run_id = detail["run"]["run_id"]
    copy_id = f"CLM-1021-E{run_id}"
    copy = api.get(f"/api/claims/{copy_id}").json()
    assert copy["status"] == "awaiting_sign_off"
    assert detail["run"]["status"] == "finished"
    assert saved_steps(copy["thread_id"]) == []
    assert all(
        saved_steps(api.get(f"/api/claims/{c}").json()["thread_id"]) == []
        for c in detail["run"]["claim_ids"]
    )
    refused = api.post(f"/api/claims/{copy_id}/sign-off", headers=as_("Dana"))
    assert refused.status_code == 409


def test_a_stopped_evaluation_shows_as_stopped_and_no_dispatch_carries_it_on(api):
    run = api.post(
        "/api/runs/evaluations",
        json={
            "n": 5,
            "model": "stub",
            "reasoning_effort": "none",
            "eval_set": "held_out",
            "tiny": True,
        },
    ).json()
    copy_id = run["claim_ids"][0]
    stopped = StubModel(messages=stopped_after_reading_the_claim(copy_id))
    with pytest.raises(KeyboardInterrupt):
        harness.work_claim(copy_id, run["run_id"], stopped)
    api.post("/api/runs/stop", json={"started_before": "2999-01-01T00:00:00+00:00"})
    assert api.get("/api/evaluations").json()[0]["run"]["status"] == "stopped"

    lines = dispatcher.dispatch(25, declines)
    assert len(lines) == 25
    assert not any(copy_id in line for line in lines)
    assert api.get(f"/api/claims/{copy_id}").json()["status"] == "in_progress"


def test_the_service_starts_an_evaluation_at_once(api, monkeypatch):
    monkeypatch.setattr(service, "claim_model", declines)
    start = {"eval_set": "held_out", "tiny": True, "n": 5}
    with TestClient(service.app) as agent_service:
        response = agent_service.post("/evaluations", json=start)
    assert response.status_code == 202
    assert response.json() == start
    run = api.get("/api/evaluations").json()[0]["run"]
    assert (run["eval_set"], run["tiny"], run["status"]) == (
        "held_out",
        True,
        "finished",
    )
    assert service.running.acquire(blocking=False)
    service.running.release()


def test_an_evaluation_is_refused_while_a_run_is_going(api):
    service.running.acquire()
    try:
        with TestClient(service.app) as agent_service:
            response = agent_service.post(
                "/evaluations", json={"eval_set": "evaluation", "tiny": False, "n": 25}
            )
    finally:
        service.running.release()
    assert response.status_code == 409
