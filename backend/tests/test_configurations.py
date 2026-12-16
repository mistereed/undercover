from pathlib import Path

from backend.tests.test_evaluations import decide, evaluation
from backend.tests.versions import add_round, add_version, set_run

INSTRUCTIONS = Path("backend/instructions")


def read(name):
    return (INSTRUCTIONS / name).read_text(encoding="utf-8")


def versions(client):
    return client.get("/api/configurations").json()


def test_seeding_makes_version_1_of_the_configuration_and_the_recipe(client):
    [first] = versions(client)
    assert first["version"] == 1
    assert first["state"] == "current"
    assert first["instructions"] == read("claim.md")
    assert (first["model"], first["reasoning_effort"]) == ("openai/gpt-6-luna", "low")
    assert first["proposed_by"] == "Original setup"
    assert first["approved_by"] is None
    assert first["held_out"] is None
    [recipe] = client.get("/api/recipes").json()
    assert recipe["version"] == 1
    assert recipe["recipe"] == read("recipe.md")
    assert "Call read_results" in recipe["recipe"]
    assert recipe["changes"] == []


def test_a_run_records_the_current_version(client):
    add_version(2, "current")
    dispatch = client.post(
        "/api/runs/dispatches", json={"n": 3, "claim_ids": []}
    ).json()
    started = client.post("/api/runs/evaluations", json=evaluation()).json()
    for run in (dispatch, started):
        assert run["config_version"] == 2
        assert (run["model"], run["reasoning_effort"]) == (
            "openai/gpt-6-luna",
            "medium",
        )
        assert run["round_id"] is None


def test_the_claim_agent_gets_a_version_with_no_scores(client):
    add_version(2)
    second = client.get("/api/configurations/2/agent").json()
    assert second == {
        "version": 2,
        "instructions": "Instructions 2.",
        "model": "openai/gpt-6-luna",
        "reasoning_effort": "medium",
    }
    assert client.get("/api/configurations/current/agent").json()["version"] == 1
    assert client.get("/api/configurations/9/agent").status_code == 404
    assert client.get("/api/configurations/latest/agent").status_code == 422


def held_out_run(
    client, right, *, tiny=False, round_id: int | None = 1, status="finished"
):
    """An evaluation of the held-out set whose first claims are decided, so many of
    them right. Undecided claims count as referrals."""
    body = evaluation("held_out", tiny=tiny, n=25)
    run = client.post("/api/runs/evaluations", json=body).json()
    detail = client.get(f"/api/evaluations/{run['run_id']}").json()
    approvals = [c for c in detail["claims"] if c["handler_decision"] == "approve"]
    for claim in approvals[:right]:
        decide(client, claim["claim_id"], "approve", claim["handler_payout"])
        client.post(
            f"/api/claims/{claim['claim_id']}/model-calls",
            json={
                "run_id": run["run_id"],
                "input_tokens": 1,
                "output_tokens": 1,
                "cost": 0.05,
            },
        )
    set_run(run["run_id"], round_id=round_id, status=status)


def test_a_versions_scores_are_the_averages_of_its_rounds_whole_set_runs(client):
    add_round()
    held_out_run(client, 2)
    held_out_run(client, 6)
    expected = versions(client)[0]["held_out"]
    # Every other claim counts as a referral, right where the handler referred it.
    referred = round(expected["accuracy"] * 25 - 4)
    assert expected["runs"] == 2
    assert expected["accuracy"] == (2 + 6) / 2 / 25 + referred / 25
    assert round(expected["cost_per_claim"], 6) == (2 + 6) / 2 * 0.05 / 25
    assert expected["grade"] is None

    held_out_run(client, 9, round_id=None)
    held_out_run(client, 1, tiny=True)
    held_out_run(client, 9, status="stopped")
    held_out_run(client, 9, status="running")
    assert versions(client)[0]["held_out"] == expected


def test_a_version_shows_what_it_changed_from_the_one_it_was_made_from(client):
    first = read("claim.md")
    changed = first.replace(
        "Amounts are in US dollars.", "Refer a claim with no receipts."
    )
    add_version(2, "rolled_back", instructions=changed)
    detail = client.get("/api/configurations/2").json()
    assert detail["version"]["approved_by"] == "Dana Whitfield"
    assert detail["before"]["version"] == 1
    lines = detail["changes"]
    assert [x["kind"] for x in lines] == [
        "gap",
        "same",
        "same",
        "same",
        "removed",
        "added",
    ]
    assert "Amounts are in US dollars." in lines[-2]["text"]
    assert "Refer a claim with no receipts." in lines[-1]["text"]
    nothing = client.get("/api/configurations/1").json()
    assert nothing["before"] is None
    assert nothing["changes"] == []
    assert client.get("/api/configurations/9").status_code == 404


def test_with_model_name_set_every_version_uses_its_model(client, monkeypatch):
    monkeypatch.setenv("MODEL_NAME", "openrouter/free")
    run = client.post("/api/runs/dispatches", json={"n": 3, "claim_ids": []}).json()
    assert (run["model"], run["reasoning_effort"]) == ("openrouter/free", "default")
