import pytest

from backend.tests.sign_in import as_
from backend.tests.test_claims import decide, pay, start
from backend.tests.test_payout import line, payout


def in_force(client):
    return client.get("/api/settings").json()


def change(client, name="Dana", **values):
    settings = in_force(client)["settings"] | values
    return client.post("/api/settings", json=settings, headers=as_(name))


def test_the_first_settings_come_from_data(client):
    first = in_force(client)
    assert first["settings"] == {
        "approval_limit": 1000.0,
        "objectives": {"accuracy": 0.6, "grade": 1.0},
        "noise": {
            "accuracy": 0.1,
            "grade": 0.15,
            "cost_per_claim": 0.15,
            "seconds_per_claim": 0.15,
        },
        "tolerance": {
            "accuracy": 0.1,
            "grade": 0.15,
            "cost_per_claim": 1.0,
            "seconds_per_claim": 0.25,
        },
        "spending_limit": 0.5,
        "agents_at_once": 25,
    }
    assert first["changes"] == []
    assert first["models_allowed"][0] == {
        "model": "openai/gpt-6-luna",
        "reasoning_efforts": ["none", "low", "medium"],
        "input_price": 0.1,
        "output_price": 0.5,
    }
    assert len(first["models_allowed"]) == 3


def test_a_change_records_who_made_it_and_when(client):
    noise = in_force(client)["settings"]["noise"] | {"grade": 0.2}
    assert change(client, spending_limit=0.75).status_code == 200
    assert change(client, noise=noise).status_code == 200
    after = in_force(client)
    assert after["settings"]["spending_limit"] == 0.75
    assert after["settings"]["noise"]["grade"] == 0.2
    newest, first = after["changes"]
    assert (newest["setting"], newest["old"], newest["new"]) == (
        "noise.grade",
        0.15,
        0.2,
    )
    assert (first["setting"], first["old"], first["new"]) == (
        "spending_limit",
        0.5,
        0.75,
    )
    assert {c["changed_by"] for c in after["changes"]} == {"Dana Whitfield"}
    assert all(c["changed_at"] for c in after["changes"])


def test_only_a_senior_handler_changes_the_settings(client):
    before = in_force(client)
    refused = change(client, "Marcus", spending_limit=50)
    assert refused.status_code == 403
    assert refused.json()["detail"] == "Marcus Oyelaran can't change the settings"
    unsigned = client.post("/api/settings", json=before["settings"])
    assert unsigned.status_code == 401
    assert in_force(client) == before


@pytest.mark.parametrize(
    "values",
    [
        {"approval_limit": -1},
        {"agents_at_once": 0},
        {"agents_at_once": 26},
        {"spending_limit": 0},
        {"objectives": {"accuracy": 1.2, "grade": 1}},
        {"objectives": {"accuracy": 0.6, "grade": 4}},
    ],
)
def test_values_outside_sensible_bounds_are_refused(client, values):
    assert change(client, **values).status_code == 422
    assert in_force(client)["changes"] == []


def test_a_new_approval_limit_applies_to_the_decisions_after_it(client):
    expense = [line("Surgery", 1550, "expense")]
    before = payout(client, "POL-2001", "emergency_medical", expense).json()
    assert before["needs_sign_off"] is True
    start(client)
    assert decide(client, payout=1500).json()["status"] == "awaiting_sign_off"

    change(client, approval_limit=2000)

    assert pay(client, 1500).status_code == 403
    assert "$1,000.00" in pay(client, 1500).json()["detail"]
    start(client, "CLM-1002")
    decided = decide(client, payout=1500, claim_id="CLM-1002").json()
    assert decided["status"] == "in_progress"
    assert decided["decision"]["approval_limit"] == 2000
    assert pay(client, 1500, "CLM-1002").json()["status"] == "decided"
    after = payout(client, "POL-2001", "emergency_medical", expense).json()
    assert after["needs_sign_off"] is False


def test_a_lower_limit_leaves_an_earlier_decision_payable(client):
    start(client)
    decide(client, payout=800)
    change(client, approval_limit=500)
    assert pay(client, 800).json()["status"] == "decided"


def test_with_model_name_set_its_model_is_the_only_one_allowed(client, monkeypatch):
    monkeypatch.setenv("MODEL_NAME", "openrouter/free")
    assert in_force(client)["models_allowed"] == [
        {
            "model": "openrouter/free",
            "reasoning_efforts": ["default"],
            "input_price": 0.0,
            "output_price": 0.0,
        }
    ]
