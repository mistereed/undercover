import httpx
import pytest
from sqlalchemy import func, select

from backend import agent_service as agent_service_module
from backend import db, scoring
from backend.scoring import Answer, Scored
from backend.tests.sign_in import as_


def evaluation(eval_set="evaluation", tiny=True, n=5, round_id=None):
    return {
        "n": n,
        "eval_set": eval_set,
        "tiny": tiny,
        "round_id": round_id,
    }


def count(table, *where):
    with db.engine().connect() as conn:
        return conn.execute(
            select(func.count()).select_from(table).where(*where)
        ).scalar()


def statuses(client):
    return [(c["claim_id"], c["status"]) for c in client.get("/api/claims").json()]


def decide(client, claim_id, verdict, payout):
    client.post(f"/api/claims/{claim_id}/start", json={"thread_id": f"{claim_id}-t"})
    return client.post(
        f"/api/claims/{claim_id}/decision",
        json={
            "decision": verdict,
            "payout": payout,
            "reason": "As the policy says.",
            "policy_section": "3. Trip Delay",
        },
    )


def test_seeding_stores_both_labelled_sets_out_of_the_queue(client):
    assert count(db.labelled_claims) == 50
    for eval_set in ("evaluation", "held_out"):
        assert (
            count(db.labelled_claims, db.labelled_claims.c.eval_set == eval_set) == 25
        )
        assert (
            count(
                db.labelled_claims,
                db.labelled_claims.c.eval_set == eval_set,
                db.labelled_claims.c.tiny,
            )
            == 5
        )
    assert count(db.handler_decisions) == 50
    queue = client.get("/api/claims").json()
    assert len(queue) == 25
    assert queue[-1]["claim_id"] == "CLM-1025"


def test_an_evaluation_works_copies_and_leaves_the_queue_as_it_was(client):
    before = statuses(client)
    run = client.post("/api/runs/evaluations", json=evaluation()).json()
    run_id = run["run_id"]
    assert run["kind"] == "evaluation"
    assert run["claim_ids"] == [
        f"{claim_id}-E{run_id}"
        for claim_id in ("CLM-1007", "CLM-1015", "CLM-1017", "CLM-1020", "CLM-1021")
    ]
    copy = client.get(f"/api/claims/CLM-1007-E{run_id}").json()
    assert copy["claim"]["claim_id"] == f"CLM-1007-E{run_id}"
    assert copy["evaluation_id"] == run_id
    assert copy["status"] == "waiting"
    assert statuses(client) == before
    assert client.get("/api/claims/CLM-1007").json()["evaluation_id"] is None


def test_the_held_out_set_copies_all_25_claims_with_their_records(client):
    run = client.post(
        "/api/runs/evaluations", json=evaluation("held_out", tiny=False, n=25)
    ).json()
    assert len(run["claim_ids"]) == 25
    assert run["claim_ids"][0] == f"CLM-1101-E{run['run_id']}"
    copy = client.get(f"/api/claims/{run['claim_ids'][0]}").json()
    assert copy["policy"]["policy_id"] == "POL-2101"
    assert copy["customer"]["customer_id"] == "CUS-3101"
    assert (run["eval_set"], run["tiny"], run["n"]) == ("held_out", False, 25)


def test_a_copy_holds_nothing_from_the_handlers_decisions(client):
    run_id = client.post("/api/runs/evaluations", json=evaluation()).json()["run_id"]
    copy = client.get(f"/api/claims/CLM-1021-E{run_id}")
    with db.engine().connect() as conn:
        handler = (
            conn.execute(
                select(db.handler_decisions).where(
                    db.handler_decisions.c.claim_id == "CLM-1021"
                )
            )
            .mappings()
            .one()
        )
    assert copy.json()["decision"] is None
    assert handler["reason"] not in copy.text
    assert "handler" not in copy.text


def test_nobody_can_sign_off_a_copy(client):
    run_id = client.post("/api/runs/evaluations", json=evaluation()).json()["run_id"]
    copy_id = f"CLM-1021-E{run_id}"
    assert decide(client, copy_id, "approve", 1250).json()["status"] == (
        "awaiting_sign_off"
    )
    response = client.post(f"/api/claims/{copy_id}/sign-off", headers=as_("Dana"))
    assert response.status_code == 409
    assert response.json()["detail"] == f"{copy_id} is a copy in evaluation {run_id}"


def test_the_measures_match_ones_worked_out_by_hand():
    def scored(agent, handler, cost=0.01, seconds=10.0):
        return Scored(
            agent=agent, handler=handler, model_cost=cost, seconds=seconds, grade=None
        )

    claims = [
        scored(Answer("approve", 420), Answer("approve", 420)),  # right
        scored(Answer("approve", 100.5), Answer("approve", 100)),  # within a dollar
        scored(Answer("approve", 300), Answer("approve", 250)),  # wrong amount: $50
        scored(Answer("decline", 0), Answer("approve", 600)),  # wrongful decline
        scored(Answer("approve", 900), Answer("decline", 0)),  # wrongful approval
        scored(Answer("refer", 0), Answer("approve", 200)),  # needless referral
        scored(scoring.agent_answer(None, None), Answer("approve", 80)),  # undecided
        scored(Answer("decline", 0), Answer("decline", 0)),  # right
        scored(Answer("refer", 0), Answer("refer", 0)),  # right
        scored(Answer("approve", 700), Answer("refer", 0), 0.03, 30.0),  # wrongful
    ]
    measures = scoring.measures(claims, seconds=95.0)
    # 5 decisions match; 4 of them are within a dollar.
    assert measures.decision_accuracy == 0.5
    assert measures.accuracy == 0.4
    # 0 + 0.50 + 50 + 1,500 + 900 + 50 + 50 + 0 + 0 + 700
    assert measures.cost_of_mistakes == 3250.5
    # 3 referrals, the undecided one counted among them
    assert measures.straight_through == 0.7
    assert measures.model_cost_per_claim == pytest.approx(0.012)
    assert measures.seconds_per_claim == 12.0
    assert measures.seconds == 95.0


def test_measures_of_no_claims_are_zero():
    assert scoring.measures([], 0.0).decision_accuracy == 0.0


def test_an_evaluation_records_each_claims_answer_cost_and_time(client):
    run_id = client.post("/api/runs/evaluations", json=evaluation()).json()["run_id"]
    approved = f"CLM-1007-E{run_id}"
    decide(client, approved, "approve", 50)
    client.post(f"/api/claims/{approved}/payment", json={"amount": 50})
    decide(client, f"CLM-1015-E{run_id}", "approve", 300)
    client.post(
        f"/api/claims/{approved}/model-calls",
        json={"run_id": run_id, "input_tokens": 900, "output_tokens": 80, "cost": 0.02},
    )
    client.post(
        f"/api/claims/{approved}/work",
        json={
            "run_id": run_id,
            "started_at": "2026-12-15T15:00:00+00:00",
            "seconds": 7,
        },
    )
    client.post(f"/api/runs/{run_id}/finish")

    detail = client.get(f"/api/evaluations/{run_id}").json()
    run = detail["run"]
    assert (run["eval_set"], run["tiny"], run["n"], run["status"]) == (
        "evaluation",
        True,
        5,
        "finished",
    )
    assert (run["model"], run["reasoning_effort"]) == ("openai/gpt-6-luna", "low")
    first, second, *rest = detail["claims"]
    assert first == {
        "claim_id": approved,
        "source_claim_id": "CLM-1007",
        "customer_name": first["customer_name"],
        "status": "decided",
        "decision": "approve",
        "payout": 50.0,
        "reason": "As the policy says.",
        "handler_decision": "approve",
        "handler_payout": 50.0,
        "right": True,
        "mistake_cost": 0.0,
        "letter": None,
        "grade": None,
        "same_grounds": None,
        "same_section": None,
        "model_cost": 0.02,
        "seconds": 7.0,
    }
    assert (second["handler_decision"], second["mistake_cost"]) == ("decline", 300.0)
    assert [c["decision"] for c in rest] == [None, None, None]
    measures = detail["measures"]
    # The three undecided count as referrals: the handler referred CLM-1017, a
    # match, and approved CLM-1020 and CLM-1021, two needless referrals.
    assert measures["decision_accuracy"] == 0.4
    assert measures["cost_of_mistakes"] == 300 + 50 + 50
    assert measures["straight_through"] == 0.4
    assert detail["model_cost"] == 0.02


def test_the_evaluations_are_listed_newest_first(client):
    first = client.post("/api/runs/evaluations", json=evaluation()).json()["run_id"]
    client.post("/api/runs/dispatches", json={**evaluation(), "claim_ids": []})
    second = client.post("/api/runs/evaluations", json=evaluation("held_out")).json()[
        "run_id"
    ]
    listed = client.get("/api/evaluations").json()
    assert [e["run"]["run_id"] for e in listed] == [second, first]
    assert listed[0]["run"]["claim_ids"][0] == f"CLM-1104-E{second}"
    assert listed[0]["measures"]["straight_through"] == 0.0


def test_a_dispatch_is_not_an_evaluation(client):
    run_id = client.post(
        "/api/runs/dispatches", json={**evaluation(), "claim_ids": []}
    ).json()["run_id"]
    assert client.get(f"/api/evaluations/{run_id}").status_code == 404


def test_a_start_passes_the_set_and_n_to_the_agents_service(client, monkeypatch):
    sent = []

    def agent_service(url, json, **_):
        sent.append((url, json))
        return httpx.Response(202, json=json)

    monkeypatch.setenv("UNDERCOVER_AGENT", "http://127.0.0.1:8003")
    monkeypatch.setattr(agent_service_module.httpx, "post", agent_service)
    start = {"eval_set": "held_out", "tiny": True, "n": 5}
    response = client.post("/api/evaluations", json=start, headers=as_("Priya"))
    assert response.status_code == 202
    assert response.json() == start
    assert sent == [("http://127.0.0.1:8003/evaluations", start)]


def test_an_evaluation_start_says_when_the_service_is_not_running(client):
    response = client.post(
        "/api/evaluations",
        json={"eval_set": "evaluation", "tiny": False, "n": 25},
        headers=as_("Dana"),
    )
    assert response.status_code == 503


def test_an_evaluation_needs_one_of_our_two_sets(client):
    response = client.post(
        "/api/evaluations",
        json={"eval_set": "harder", "tiny": False, "n": 3},
        headers=as_("Dana"),
    )
    assert response.status_code == 422
