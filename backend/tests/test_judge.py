import json
import time

import httpx
import pytest
from openrouter import OpenRouter
from openrouter.components import DecisionsResponse
from sqlalchemy import select

from backend import db, judge

# conftest.py replaces judge.ask in every test, so this is the real call.
REAL_ASK = judge.ask

LIKELY_B = {"0": 0.05, "1": 0.1, "2": 0.8, "3": 0.05}


def verdict(score=2.0, probabilities=None, grounds=0.9, section=0.2, cost=0.0004):
    """Jev's response, in the shape its endpoint returns."""
    return {
        "answers": {
            "grade": {
                "type": "score",
                "score": score,
                "probabilities": probabilities or LIKELY_B,
            },
            "same_grounds": {"type": "noul", "noul": grounds},
            "same_section": {"type": "noul", "noul": section},
        },
        "model": judge.JEV,
        "usage": {"input_tokens": 500, "output_tokens": 3, "cost": cost},
    }


def answers(monkeypatch, reply):
    """Replace the one call to Jev, and return the explanations it was given."""
    asked = []

    def stand_in(explanation):
        asked.append(explanation)
        return DecisionsResponse.model_validate(reply(explanation))

    monkeypatch.setattr(judge, "ask", stand_in)
    return asked


def decide(client, claim_id, reason="As the policy says."):
    client.post(f"/api/claims/{claim_id}/start", json={"thread_id": f"{claim_id}-t"})
    client.post(
        f"/api/claims/{claim_id}/decision",
        json={
            "decision": "decline",
            "payout": 0,
            "reason": reason,
            "policy_section": "3. Trip Delay",
        },
    )


def evaluate(client, tiny=True, decided=5):
    """Open an evaluation, decide some of its claims and finish it."""
    run = client.post(
        "/api/runs/evaluations",
        json={"n": 25, "eval_set": "evaluation", "tiny": tiny, "round_id": None},
    ).json()
    for claim_id in run["claim_ids"][:decided]:
        decide(client, claim_id)
    client.post(f"/api/runs/{run['run_id']}/finish")
    return client.get(f"/api/evaluations/{run['run_id']}").json()


def test_the_letter_is_the_most_likely_level_and_the_checks_stay_probabilities(
    client, monkeypatch
):
    likely_c = {"0": 0.05, "1": 0.5, "2": 0.25, "3": 0.2}
    answers(monkeypatch, lambda _: verdict(1.6, likely_c, 0.51, 0.49))
    claim = evaluate(client)["claims"][0]
    assert (claim["letter"], claim["grade"]) == ("C", 1.6)
    assert (claim["same_grounds"], claim["same_section"]) == (0.51, 0.49)


def test_the_judge_sees_the_handlers_reason_beside_the_agents(client, monkeypatch):
    asked = answers(monkeypatch, lambda _: verdict())
    evaluate(client, decided=1)
    with db.engine().connect() as conn:
        label = conn.execute(
            select(db.handler_decisions).where(
                db.handler_decisions.c.claim_id == "CLM-1007"
            )
        ).one()
    assert label.reference
    assert [e.model_dump() for e in asked] == [
        {
            "handler": {
                "decision": label.decision,
                "reason": label.reason,
                "reference": label.reference,
            },
            "agent": {
                "decision": "decline",
                "reason": "As the policy says.",
                "section": "3. Trip Delay",
            },
        }
    ]


def test_the_judges_cost_is_kept_apart_from_the_claim_agents(client, monkeypatch):
    answers(monkeypatch, lambda _: verdict(cost=0.0004))
    detail = evaluate(client)
    assert detail["judge_cost"] == pytest.approx(0.002)
    assert detail["model_cost"] == 0


def test_an_undecided_claim_gets_f_without_asking(client, monkeypatch):
    asked = answers(monkeypatch, lambda _: verdict(2.0))
    detail = evaluate(client, decided=4)
    assert len(asked) == 4
    undecided = detail["claims"][4]
    assert (undecided["letter"], undecided["grade"]) == ("F", 0)
    assert detail["measures"]["grade"] == pytest.approx(8 / 5)


def test_a_claim_the_judge_cant_grade_is_left_out_of_the_average(client, monkeypatch):
    def fails_once(explanation):
        if len(asked) == 1:
            raise httpx.ReadTimeout("The judge took too long.")
        return verdict(2.5)

    asked = answers(monkeypatch, fails_once)
    detail = evaluate(client)
    assert detail["run"]["status"] == "finished"
    assert sorted(str(c["letter"]) for c in detail["claims"]) == ["B"] * 4 + ["None"]
    assert detail["measures"]["grade"] == 2.5


def test_a_run_with_no_graded_claims_has_no_grade(client):
    detail = evaluate(client)
    assert detail["measures"]["grade"] is None
    assert detail["judge_cost"] == 0


def test_25_claims_are_graded_at_once(client, monkeypatch):
    def slow(_):
        time.sleep(1)
        return verdict()

    asked = answers(monkeypatch, slow)
    run = client.post(
        "/api/runs/evaluations",
        json={"n": 25, "eval_set": "evaluation", "tiny": False, "round_id": None},
    ).json()
    for claim_id in run["claim_ids"]:
        decide(client, claim_id)
    started = time.monotonic()
    client.post(f"/api/runs/{run['run_id']}/finish")
    assert time.monotonic() - started < 5
    assert len(asked) == 25


def test_a_free_model_is_never_judged(client, monkeypatch):
    asked = answers(monkeypatch, lambda _: verdict())
    monkeypatch.setenv("MODEL_NAME", "openrouter/free")
    detail = evaluate(client, decided=4)
    assert asked == []
    assert {c["letter"] for c in detail["claims"]} == {None}


def test_a_dispatch_is_not_graded(client, monkeypatch):
    asked = answers(monkeypatch, lambda _: verdict())
    run = client.post(
        "/api/runs/dispatches", json={"n": 1, "claim_ids": ["CLM-1001"]}
    ).json()
    client.post(f"/api/runs/{run['run_id']}/finish")
    assert asked == []


@pytest.fixture
def new_client():
    judge.client.cache_clear()
    yield
    judge.client.cache_clear()


EXPLANATION = judge.Explanation(
    handler=judge.HandlerReason(decision="decline", reason="Late.", reference="3"),
    agent=judge.AgentReason(decision="decline", reason="Late.", section="3"),
)


@pytest.mark.usefixtures("new_client")
def test_the_judges_address_is_read_once_from_the_environment(monkeypatch):
    monkeypatch.setenv("OPENROUTER_URL", "http://127.0.0.1:8005")
    assert judge.client()[1] == "http://127.0.0.1:8005"
    monkeypatch.setenv("OPENROUTER_URL", "http://127.0.0.1:9")
    assert judge.client()[1] == "http://127.0.0.1:8005"
    judge.client.cache_clear()
    monkeypatch.delenv("OPENROUTER_URL")
    assert judge.client()[1] == "https://openrouter.ai"


def transport(monkeypatch, respond):
    """Point the real call at a transport of our own, and return what it was sent."""
    sent = []

    def handle(request):
        sent.append(request)
        return respond()

    http = httpx.Client(transport=httpx.MockTransport(handle))
    openrouter = OpenRouter(api_key="test", client=http)
    monkeypatch.setattr(judge, "client", lambda: (openrouter, "http://127.0.0.1:8005"))
    return sent


def test_the_call_goes_to_the_decisions_endpoint_with_ten_seconds(monkeypatch):
    sent = transport(monkeypatch, lambda: httpx.Response(200, json=verdict()))
    assert REAL_ASK(EXPLANATION).model_dump()["answers"]["grade"]["score"] == 2.0
    [request] = sent
    assert str(request.url) == "http://127.0.0.1:8005/api/alpha/decisions"
    assert set(request.extensions["timeout"].values()) == {10.0}
    body = json.loads(request.content)
    assert body["model"] == "typesafe/jev-1.13"
    assert list(body["questions"]) == ["grade", "same_grounds", "same_section"]


def test_a_failed_call_is_not_tried_again(monkeypatch):
    sent = transport(monkeypatch, lambda: httpx.Response(503, json={}))
    monkeypatch.setattr(judge, "ask", REAL_ASK)
    assert judge.grade(EXPLANATION) is None
    assert len(sent) == 1
