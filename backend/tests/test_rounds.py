import json

import pytest
from sqlalchemy import func, insert, select, update

from backend import agent_service, db, judge, rounds
from backend.records import load
from backend.tests.sign_in import as_

LUNA = "openai/gpt-6-luna"
CHANGE = {
    "kind": "change",
    "instructions": "Refer a claim with no receipts.",
    "model": LUNA,
    "reasoning_effort": "medium",
    "reason": "It approves claims with documents missing.",
}
RECIPE = {
    "kind": "recipe",
    "recipe": "1. Call read_results.\n2. Propose one general change.",
    "reason": "Rules for single claims didn't carry over.",
}
ROUNDS = "/api/runs/rounds"


@pytest.fixture(autouse=True)
def a_judge(monkeypatch):
    """Every decided claim gets a B, with the same grounds and not the section."""

    def grade(explanation):
        if explanation.agent is None:
            return judge.UNDECIDED
        return judge.Grade(
            grade=2, letter="B", same_grounds=0.9, same_section=0.2, cost=0.0001
        )

    monkeypatch.setattr(judge, "grade", grade)


def open_round(client):
    body = {"thread_id": "round-abc", "handler_id": "HND-01"}
    return client.post(ROUNDS, json=body).json()["round_id"]


def post(client, round_id, path, body=None):
    return client.post(f"{ROUNDS}/{round_id}/{path}", json=body or {})


def decide(client, round_id, approved=True, reason=""):
    body = {"handler_id": "HND-01", "approved": approved, "reason": reason}
    return post(client, round_id, "decisions", body)


def evaluate(client, round_id, eval_set, right, cost=0.001):
    """Run one of a round's evaluations: its first claims are decided as the handler
    decided them and the rest wrongly, at the same cost each."""
    run = client.post(
        "/api/runs/evaluations",
        json={"n": 25, "eval_set": eval_set, "tiny": False, "round_id": round_id},
    ).json()
    detail = client.get(f"/api/evaluations/{run['run_id']}").json()
    with db.engine().begin() as conn:
        for number, claim in enumerate(detail["claims"]):
            as_handler = number < right
            decision = claim["handler_decision"]
            wrong = "decline" if decision == "refer" else "refer"
            conn.execute(
                update(db.claims)
                .where(db.claims.c.claim_id == claim["claim_id"])
                .values(
                    status="decided",
                    decision=decision if as_handler else wrong,
                    payout=claim["handler_payout"] if as_handler else 0,
                    reason=f"Because of {claim['source_claim_id']}.",
                    policy_section="3. Trip Delay",
                )
            )
            conn.execute(
                insert(db.model_calls).values(
                    claim_id=claim["claim_id"],
                    run_id=run["run_id"],
                    input_tokens=1,
                    output_tokens=1,
                    cost=cost,
                    at=db.now(),
                )
            )
    return client.post(f"/api/runs/{run['run_id']}/finish").json()


def evaluate_three(client, round_id, right, cost=0.001):
    for eval_set in ("evaluation", "held_out", "held_out"):
        evaluate(client, round_id, eval_set, right, cost)


@pytest.fixture
def round_id(client):
    """An open round on version 1, which has its first evaluations, 17 right of 25."""
    opened = open_round(client)
    evaluate_three(client, opened, 17)
    return opened


def get_round(client, round_id):
    return client.get(f"/api/rounds/{round_id}").json()


def states(client):
    versions = client.get("/api/configurations").json()
    return {v["version"]: v["state"] for v in versions}


def spend(round_id, cost):
    with db.engine().begin() as conn:
        conn.execute(
            insert(db.improver_calls).values(
                round_id=round_id,
                input_tokens=1,
                output_tokens=1,
                cost=cost,
                at=db.now(),
            )
        )


def test_a_round_starts_with_the_evaluations_the_current_version_lacks(client):
    body = {"thread_id": "round-abc", "handler_id": "HND-01"}
    work = client.post(ROUNDS, json=body).json()
    assert work["first_evaluations"] == ["evaluation", "held_out", "held_out"]
    assert work["agents_at_once"] == 25
    assert "Call read_results" in work["recipe"]
    evaluate(client, work["round_id"], "evaluation", 20)
    evaluate(client, work["round_id"], "held_out", 20)
    again = client.get(f"{ROUNDS}/{work['round_id']}").json()
    assert again["first_evaluations"] == ["held_out"]
    second = client.post(ROUNDS, json=body)
    assert second.status_code == 409
    assert second.json()["detail"] == "Round 1 is still open."


def test_the_improver_sees_its_mistakes_and_nothing_held_out_but_the_scores(
    client, round_id
):
    with db.engine().begin() as conn:
        conn.execute(
            update(db.grades)
            .where(db.grades.c.claim_id.like("CLM-1003-E%"))
            .values(grade=0.4, letter="F")
        )
    results = client.get(f"{ROUNDS}/{round_id}/results").json()
    assert results["current_version"]["version"] == 1
    assert results["scores"]["held_out"]["runs"] == 2
    assert results["scores"]["held_out"]["accuracy"] == 0.68
    assert results["spending_left"] == pytest.approx(0.5 - 75 * 0.0011)
    assert [m["model"] for m in results["models_allowed"]][0] == LUNA
    assert results["objectives_on_the_held_out_set"] == {"accuracy": 0.6, "grade": 1.0}
    assert "improves by more than its noise" in results["rule"]

    wrong = results["evaluation_set"]["wrong"]
    weakest = results["evaluation_set"]["explained_least_well"]
    assert len(wrong) == 25 - 17
    assert len(weakest) == 5
    assert weakest[0]["claim_id"] == "CLM-1003"
    labels = {d["claim_id"]: d for d in load("evals/decisions.json")}
    for claim in [*wrong, *weakest]:
        label = labels[claim["claim_id"]]
        for field in ("decision", "payout", "reason", "reference"):
            assert claim["handler"][field] == label[field]
        assert claim["agent"]["section"] == "3. Trip Delay"
        assert claim["judge"]["same_grounds"] == 0.9
        assert claim["judge"]["same_section"] == 0.2

    text = json.dumps(results)
    for label in load("evals/held_out_decisions.json"):
        assert label["claim_id"] not in text
        assert json.dumps(label["reason"]) not in text
    for claim in load("evals/held_out_claims.json"):
        assert json.dumps(claim["summary"]) not in text


def test_a_proposal_changes_nothing_until_it_is_approved(client, round_id):
    assert post(client, round_id, "proposal", CHANGE).json() == "change_waiting"
    assert states(client) == {1: "current"}
    waiting = get_round(client, round_id)
    assert waiting["stage"] == "change_waiting"
    proposal = waiting["proposal"]
    assert (proposal["model"], proposal["reasoning_effort"]) == (LUNA, "medium")
    assert proposal["reasoning_effort_before"] == "low"
    assert proposal["changes"][-1] == {
        "kind": "added",
        "text": "Refer a claim with no receipts.",
    }

    assert decide(client, round_id).json() == "improver_working"
    assert states(client) == {1: "current", 2: "under_test"}
    version = client.get("/api/configurations/2").json()["version"]
    assert version["approved_by"] == "Dana Whitfield"
    assert version["proposed_by"] == "The improver in round 1"
    assert version["reason"] == CHANGE["reason"]
    [decision] = get_round(client, round_id)["decisions"]
    assert (decision["kind"], decision["approved"]) == ("change", True)
    assert decision["handler"] == "Dana Whitfield"
    assert decision["proposal_reason"] == CHANGE["reason"]


def test_a_rejection_needs_a_reason_and_saves_no_version(client, round_id):
    assert decide(client, round_id).status_code == 400
    post(client, round_id, "proposal", CHANGE)
    refused = decide(client, round_id, approved=False, reason=" ")
    assert refused.status_code == 400
    assert "Say why" in refused.json()["detail"]
    assert get_round(client, round_id)["stage"] == "change_waiting"
    decide(client, round_id, approved=False, reason="Too many rules.")
    assert states(client) == {1: "current"}
    found = get_round(client, round_id)
    assert (found["stage"], found["proposal"]) == ("improver_working", None)
    assert found["decisions"][0]["reason"] == "Too many rules."


@pytest.mark.parametrize(
    ("model", "effort"), [("anthropic/claude-x", "low"), (LUNA, "high")]
)
def test_a_model_that_isnt_allowed_never_waits_for_a_handler(
    client, round_id, model, effort
):
    proposal = {**CHANGE, "model": model, "reasoning_effort": effort}
    refused = post(client, round_id, "proposal", proposal)
    assert refused.status_code == 400
    assert refused.json()["detail"].startswith(f"{model} at {effort} isn't allowed.")
    assert get_round(client, round_id)["proposal"] is None


def approve_change(client, round_id, **values):
    post(client, round_id, "proposal", CHANGE | values)
    decide(client, round_id)


def test_a_kept_version_becomes_the_current_one(client, round_id):
    approve_change(client, round_id)
    evaluate_three(client, round_id, 20)
    runs = client.get("/api/evaluations").json()[:3]
    assert {r["run"]["config_version"] for r in runs} == {2}
    assert {r["run"]["round_id"] for r in runs} == {round_id}
    given = post(client, round_id, "verdict").json()
    assert (given["kept"], given["why"]) == (True, "It improved accuracy")
    assert given["current_version"] == 2
    assert given["held_out_before"]["accuracy"] == 0.68
    assert given["held_out_after"]["accuracy"] == 0.8
    assert states(client) == {1: "kept", 2: "current"}
    found = get_round(client, round_id)
    assert (found["stage"], found["kept"], found["version"]) == ("verdict", True, 2)
    dispatch = client.post("/api/runs/dispatches", json={"n": 1, "claim_ids": []})
    assert dispatch.json()["config_version"] == 2


def test_a_version_rolled_back_leaves_the_current_one(client, round_id):
    approve_change(client, round_id)
    evaluate_three(client, round_id, 22, cost=0.0021)
    given = post(client, round_id, "verdict").json()
    assert given["why"] == "It did worse on cost per claim, by more than the tolerance"
    assert given["current_version"] == 1
    assert states(client) == {1: "current", 2: "rolled_back"}
    assert get_round(client, round_id)["held_out_after"]["accuracy"] == 0.88
    again = post(client, round_id, "proposal", CHANGE)
    assert again.status_code == 400
    assert "already has its change" in again.json()["detail"]
    assert post(client, round_id, "verdict").status_code == 400


def test_the_next_round_follows_an_approved_recipe(client, round_id):
    post(client, round_id, "proposal", RECIPE)
    waiting = get_round(client, round_id)
    assert waiting["stage"] == "recipe_waiting"
    assert waiting["proposal"]["changes"][-1]["kind"] == "added"
    decide(client, round_id)
    newest = client.get("/api/recipes").json()[0]
    assert (newest["version"], newest["recipe"]) == (2, RECIPE["recipe"])
    assert newest["approved_by"] == "Dana Whitfield"
    post(client, round_id, "finish", {"stopped": False, "note": "Done."})
    found = get_round(client, round_id)
    assert (found["stage"], found["note"]) == ("finished", "Done.")
    assert (found["version"], found["recipe_version"]) == (None, 1)
    work = client.get(f"{ROUNDS}/{open_round(client)}").json()
    assert work["recipe"] == RECIPE["recipe"]
    assert work["first_evaluations"] == []


def test_an_evaluation_the_round_cant_afford_rolls_the_version_back(client, round_id):
    approve_change(client, round_id)
    # 75 claims at $0.001 and $0.0001 for the judge make an estimate of $0.0825.
    check = post(client, round_id, "evaluation-check").json()
    assert check["affordable"] is True
    spend(round_id, 0.5 - 0.0825 - 0.08)
    check = post(client, round_id, "evaluation-check").json()
    assert check["affordable"] is False
    assert check["why"] == (
        "Its evaluations could cost about $0.08, and $0.08 of the round's limit"
        " was left"
    )
    assert states(client) == {1: "current", 2: "rolled_back"}
    found = get_round(client, round_id)
    assert (found["kept"], found["why"]) == (False, check["why"])


def test_an_untried_model_is_estimated_by_the_larger_price_ratio(client, round_id):
    flash = "google/gemini-3.5-flash-lite"
    with db.engine().connect() as conn:
        # $0.30 in is 3 times Luna's $0.10, and $2.50 out is 5 times its $0.50.
        estimate = rounds.spending.estimate(conn, flash, LUNA, 75)
    assert estimate == pytest.approx(75 * (0.001 * 5 + 0.0001))


def test_a_model_is_estimated_at_its_highest_cost_so_far(client, round_id):
    evaluate(client, round_id, "evaluation", 10, cost=0.003)
    with db.engine().connect() as conn:
        estimate = rounds.spending.estimate(conn, LUNA, LUNA, 75)
    assert estimate == pytest.approx(75 * 0.0031)


def test_an_evaluation_cut_short_is_stopped_and_its_version_rolled_back(
    client, round_id
):
    approve_change(client, round_id)
    run = client.post(
        "/api/runs/evaluations",
        json={"n": 25, "eval_set": "evaluation", "tiny": False, "round_id": round_id},
    ).json()
    run = client.post(f"/api/runs/{run['run_id']}/finish").json()
    assert run["status"] == "stopped"
    detail = client.get(f"/api/evaluations/{run['run_id']}").json()
    assert detail["measures"]["grade"] is None
    given = post(client, round_id, "verdict").json()
    assert given["why"] == "Its evaluations were stopped before they finished"
    assert states(client)[2] == "rolled_back"


def test_what_a_round_cost_is_its_improver_its_claim_agents_and_the_judge(
    client, round_id
):
    body = {"input_tokens": 900, "output_tokens": 40, "cost": 0.02}
    post(client, round_id, "improver-calls", body)
    cost = get_round(client, round_id)["cost"]
    assert cost["improver"] == 0.02
    assert cost["claim_agents"] == pytest.approx(0.075)
    assert cost["judge"] == pytest.approx(0.0075)
    assert cost["total"] == pytest.approx(0.1025)
    spending = client.get(f"{ROUNDS}/{round_id}/spending").json()
    assert spending["open"] is True
    assert spending["left"] == pytest.approx(0.5 - 0.1025)
    spend(round_id, 1)
    assert client.get(f"{ROUNDS}/{round_id}/spending").json()["left"] == 0


@pytest.fixture
def told(monkeypatch):
    """Record what the backend tells the agent's service."""
    calls = []
    monkeypatch.setattr(
        agent_service, "tell_about_stop", lambda *args: calls.append(args)
    )
    return calls


def test_a_stopped_round_refuses_every_write(client, round_id, told):
    approve_change(client, round_id)
    running = client.post(
        "/api/runs/evaluations",
        json={"n": 1, "eval_set": "evaluation", "tiny": True, "round_id": round_id},
    ).json()["run_id"]
    stopped = client.post(f"/api/rounds/{round_id}/stop", headers=as_("Dana"))
    assert stopped.status_code == 200
    assert told == [(round_id, "round-abc")]
    for path, body in (
        ("stage", {"stage": "evaluations", "progress": 1}),
        ("proposal", CHANGE),
        ("decisions", {"handler_id": "HND-01", "approved": True, "reason": ""}),
        ("evaluation-check", {}),
        ("verdict", {}),
        ("improver-calls", {"input_tokens": 1, "output_tokens": 1, "cost": 0.1}),
        ("finish", {"stopped": False, "note": None}),
    ):
        refused = post(client, round_id, path, body)
        assert refused.status_code == 409, path
        assert refused.json()["detail"] == f"Round {round_id} has stopped."
    for path in ("", "/results"):
        assert client.get(f"{ROUNDS}/{round_id}{path}").status_code == 409
    another = {"n": 1, "eval_set": "evaluation", "tiny": True, "round_id": round_id}
    assert client.post("/api/runs/evaluations", json=another).status_code == 409
    assert client.post(f"/api/runs/{running}/finish").json()["status"] == "stopped"

    assert states(client) == {1: "current", 2: "rolled_back"}
    found = get_round(client, round_id)
    assert (found["stage"], found["kept"]) == ("stopped", None)
    assert found["note"] == "Dana Whitfield stopped it"


def test_a_round_stopped_after_its_verdict_keeps_it(client, round_id, told):
    approve_change(client, round_id)
    evaluate_three(client, round_id, 20)
    post(client, round_id, "verdict")
    client.post(f"/api/rounds/{round_id}/stop", headers=as_("Dana"))
    assert states(client) == {1: "kept", 2: "current"}
    assert get_round(client, round_id)["kept"] is True


def test_a_round_keeps_the_settings_it_started_with(client, round_id):
    settings = client.get("/api/settings").json()["settings"]
    changed = {**settings, "spending_limit": 2.0, "agents_at_once": 5}
    client.post("/api/settings", json=changed, headers=as_("Dana"))
    assert client.get(f"{ROUNDS}/{round_id}").json()["agents_at_once"] == 25
    assert get_round(client, round_id)["settings"]["spending_limit"] == 0.5


def test_a_restart_stops_a_working_round_and_leaves_a_waiting_one(client, round_id):
    post(client, round_id, "proposal", CHANGE)
    later = {"started_before": "2999-01-01T00:00:00+00:00"}
    assert client.post(f"{ROUNDS}/stop", json=later).json() == []
    decide(client, round_id)
    earlier = {"started_before": "2026-01-01T00:00:00+00:00"}
    assert client.post(f"{ROUNDS}/stop", json=earlier).json() == []
    assert client.post(f"{ROUNDS}/stop", json=later).json() == [round_id]
    found = get_round(client, round_id)
    assert found["note"] == rounds.RESTARTED
    assert states(client) == {1: "current", 2: "rolled_back"}


def test_the_rounds_are_listed_newest_first_and_read_by_the_next_improver(
    client, round_id
):
    approve_change(client, round_id)
    evaluate_three(client, round_id, 18)
    post(client, round_id, "verdict")
    post(client, round_id, "finish", {"stopped": False, "note": None})
    second = open_round(client)
    assert [r["round_id"] for r in client.get("/api/rounds").json()] == [second, 1]
    [earlier] = client.get(f"{ROUNDS}/{second}/results").json()["earlier_rounds"]
    assert (earlier["round"], earlier["version"], earlier["kept"]) == (1, 2, False)
    assert earlier["reason"] == CHANGE["reason"]
    assert client.get("/api/rounds/9").status_code == 404


def test_only_a_senior_handler_starts_decides_or_stops_a_round(client):
    answer = {"approved": True, "reason": ""}
    for path, body, action in (
        ("", {}, "start a round"),
        ("/1/decision", answer, "approve or reject the improver's proposals"),
        ("/1/stop", {}, "stop a round"),
    ):
        url = f"/api/rounds{path}"
        assert client.post(url, json=body).status_code == 401
        refused = client.post(url, json=body, headers=as_("Marcus"))
        assert refused.status_code == 403
        assert refused.json()["detail"] == f"Marcus Oyelaran can't {action}"


def test_a_start_and_an_answer_go_to_the_agents_service_with_the_handler(
    client, monkeypatch
):
    sent = []

    def start(path, body):
        sent.append((path, body))
        return {"round_id": 4}

    monkeypatch.setattr(agent_service, "start", start)
    started = client.post("/api/rounds", headers=as_("Dana"))
    assert (started.status_code, started.json()) == (202, {"round_id": 4})
    answer = {"approved": False, "reason": "Too long."}
    client.post("/api/rounds/4/decision", json=answer, headers=as_("Dana"))
    assert sent == [
        ("/rounds", {"handler_id": "HND-01"}),
        ("/rounds/4/decision", {"handler_id": "HND-01", **answer}),
    ]
    with db.engine().connect() as conn:
        recorded = select(func.count()).select_from(db.round_decisions)
        assert conn.execute(recorded).scalar() == 0


def test_an_unknown_round_is_refused(client):
    assert client.get(f"{ROUNDS}/9/spending").status_code == 404
    assert post(client, 9, "verdict").status_code == 404
