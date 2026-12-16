"""The improver's rounds through the agent's service, with stub models."""

import threading
import time
from typing import Any

import pytest
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage, ToolMessage
from sqlalchemy import delete

from agent import graph, improver, improver_api, main, service
from agent.tests.conftest import StubModel, call
from agent.tests.test_harness import declines
from backend import db, judge
from backend.tests.sign_in import as_

LUNA = "openai/gpt-6-luna"
DANA = {"handler_id": "HND-01"}
SET_SIZE = 3
APPROVE = {**DANA, "approved": True, "reason": ""}


def says(name, **args):
    message = AIMessage(content="", tool_calls=[call(name, args, name)])
    message.response_metadata = {"token_usage": {"cost": 0.001}}
    return message


def change(model=LUNA, effort="medium", reason="It approves too much."):
    return says(
        "propose_change",
        instructions="Decline a claim the wording doesn't cover.",
        model=model,
        reasoning_effort=effort,
        reason=reason,
    )


RECIPE = says(
    "propose_recipe", recipe="1. Call read_results.", reason="Single rules didn't help."
)


class Improver(StubModel):
    """A stub improver that keeps the messages it was given."""

    seen: list[Any] = []

    def _generate(self, messages, *args, **kwargs):
        self.seen.append(list(messages))
        return super()._generate(messages, *args, **kwargs)


@pytest.fixture(autouse=True)
def a_judge(monkeypatch):
    given = judge.Grade(grade=2, letter="B", same_grounds=1, same_section=1, cost=0.0)
    monkeypatch.setattr(judge, "grade", lambda _: given)


@pytest.fixture
def play(api, monkeypatch):
    """Play the improver's replies through a service of their own, with three claims
    in each labelled set to keep the rounds short."""
    with db.engine().begin() as conn:
        conn.execute(
            delete(db.labelled_claims).where(db.labelled_claims.c.position >= SET_SIZE)
        )
    monkeypatch.setattr(service, "claim_model", declines)

    def with_replies(*replies):
        stub = Improver(messages=iter(replies), seen=[])
        monkeypatch.setattr(service, "improver_model", stub)
        return stub

    return with_replies


def post(path, body):
    with TestClient(service.app) as agent_service:
        return agent_service.post(path, json=body)


def get_round(api, round_id=1):
    return api.get(f"/api/rounds/{round_id}").json()


def evaluations(api):
    """The evaluations, oldest first."""
    return [e["run"] for e in reversed(api.get("/api/evaluations").json())]


def saved(round_id_thread):
    config: Any = {"configurable": {"thread_id": round_id_thread}}
    return list(graph.memory().list(config))


def tool_results(messages):
    return [str(m.content) for m in messages if isinstance(m, ToolMessage)]


def test_a_round_from_its_first_evaluations_to_an_approved_recipe(api, play):
    stub = play(
        says("read_results"),
        change(),
        says("run_evaluation"),
        RECIPE,
        AIMessage(content="The round is done."),
    )
    started = post("/rounds", DANA)
    assert (started.status_code, started.json()) == (202, {"round_id": 1})
    first = evaluations(api)
    sets = [(r["eval_set"], r["config_version"], r["round_id"]) for r in first]
    assert sets == [("evaluation", 1, 1), ("held_out", 1, 1), ("held_out", 1, 1)]
    assert {(r["n"], r["tiny"], r["status"]) for r in evaluations(api)} == {
        (25, False, "finished")
    }
    waiting = get_round(api)
    assert waiting["stage"] == "change_waiting"
    assert waiting["proposal"]["reason"] == "It approves too much."
    assert service.running.what == ""
    assert '"evaluation_set"' in tool_results(stub.seen[1])[0]

    post("/rounds/1/decision", APPROVE)
    tried = evaluations(api)[3:]
    assert [(r["eval_set"], r["config_version"]) for r in tried] == [
        ("evaluation", 2),
        ("held_out", 2),
        ("held_out", 2),
    ]
    waiting = get_round(api)
    assert waiting["stage"] == "recipe_waiting"
    assert waiting["version"] == 2
    # Both versions decline every claim, so accuracy can't meet its objective.
    assert (waiting["kept"], waiting["why"]) == (
        False,
        "It missed the objective on accuracy",
    )
    assert '"kept": false' in tool_results(stub.seen[3])[-1]

    post("/rounds/1/decision", APPROVE)
    done = get_round(api)
    assert (done["stage"], done["note"]) == ("finished", "The round is done.")
    assert done["cost"]["improver"] == pytest.approx(0.004)
    assert api.get("/api/recipes").json()[0]["recipe"] == "1. Call read_results."
    assert [d["kind"] for d in done["decisions"]] == ["change", "recipe"]
    assert service.running.what == ""


def test_a_rejections_reason_reaches_the_improver_which_proposes_again(api, play):
    stub = play(says("read_results"), change(), change(reason="One general rule."))
    post("/rounds", DANA)
    rejected = {**DANA, "approved": False, "reason": "Too many rules for one claim."}
    assert post("/rounds/1/decision", rejected).status_code == 202
    assert tool_results(stub.seen[-1])[-1].endswith("Too many rules for one claim.")
    waiting = get_round(api)
    assert waiting["stage"] == "change_waiting"
    assert waiting["proposal"]["reason"] == "One general rule."
    assert [v["version"] for v in api.get("/api/configurations").json()] == [1]


def test_a_model_that_isnt_allowed_goes_back_to_the_improver(api, play):
    stub = play(change("anthropic/claude-x"), change())
    post("/rounds", DANA)
    [refusal] = tool_results(stub.seen[-1])
    assert "anthropic/claude-x at medium isn't allowed" in refusal
    waiting = get_round(api)
    assert waiting["proposal"]["model"] == LUNA
    assert waiting["decisions"] == []


def test_an_approval_while_a_dispatch_runs_is_refused_and_records_nothing(api, play):
    play(change())
    post("/rounds", DANA)
    service.running.take("A dispatch is running.")
    try:
        for path, body in (("/rounds/1/decision", APPROVE), ("/rounds", DANA)):
            refused = post(path, body)
            assert refused.status_code == 409
            assert refused.json()["detail"] == "A dispatch is running."
    finally:
        service.running.release()
    waiting = get_round(api)
    assert waiting["stage"] == "change_waiting"
    assert waiting["decisions"] == []


def test_the_backends_refusal_is_passed_on_and_frees_the_service(api, play):
    play(change())
    post("/rounds", DANA)
    refused = post("/rounds", DANA)
    assert (refused.status_code, refused.json()["detail"]) == (
        409,
        "Round 1 is still open.",
    )
    refused = post("/rounds/1/decision", {**APPROVE, "approved": False})
    assert refused.status_code == 400
    assert service.running.what == ""


def test_a_dispatch_is_refused_by_name_while_the_improver_works(api, play, monkeypatch):
    play()
    working, release = threading.Event(), threading.Event()

    def slow(*_):
        working.set()
        release.wait(10)

    monkeypatch.setattr(improver, "start", slow)
    start = threading.Thread(target=post, args=("/rounds", DANA))
    start.start()
    working.wait(10)
    refused = post("/dispatches", {"n": 3})
    release.set()
    start.join()
    assert refused.json()["detail"] == "Round 1's improver is working."


def test_no_claim_starts_once_the_round_has_spent_its_limit(api, play):
    play(says("read_results"), change(), says("run_evaluation"), RECIPE)
    settings = api.get("/api/settings").json()["settings"]
    cheap = {**settings, "spending_limit": 0.0015, "agents_at_once": 1}
    api.post("/api/settings", json=cheap, headers=as_("Dana"))
    # The two replies before the approval cost $0.002, over the limit of $0.0015.
    post("/rounds", DANA)
    post("/rounds/1/decision", APPROVE)
    [stopped] = evaluations(api)[3:]
    assert (stopped["eval_set"], stopped["status"]) == ("evaluation", "stopped")
    copies = api.get(f"/api/evaluations/{stopped['run_id']}").json()["claims"]
    assert {c["status"] for c in copies} == {"waiting"}
    waiting = get_round(api)
    assert waiting["why"] == "Its evaluations were stopped before they finished"
    assert api.get("/api/configurations").json()[0]["state"] == "rolled_back"


def test_a_round_that_spends_its_limit_on_the_first_evaluations_stops(
    api, play, monkeypatch
):
    stub = play(change())
    left = iter([True] * SET_SIZE + [False] * SET_SIZE)
    monkeypatch.setattr(improver_api, "may_start_claim", lambda _: next(left))
    post("/rounds", DANA)
    assert [r["status"] for r in evaluations(api)] == ["finished", "stopped"]
    found = get_round(api)
    assert (found["stage"], found["note"]) == ("stopped", improver.LIMIT_SPENT)
    assert stub.seen == []


def test_a_stopped_round_makes_no_more_calls_and_frees_the_service(api, play):
    class Stopped(Improver):
        def _generate(self, *args, **kwargs):
            reply = super()._generate(*args, **kwargs)
            api.post("/api/rounds/1/stop", headers=as_("Dana"))
            return reply

    stub = Stopped(messages=iter([says("read_results"), change()]), seen=[])
    play()
    service.improver_model = stub
    post("/rounds", DANA)
    assert len(stub.seen) == 1
    found = get_round(api)
    assert (found["stage"], found["note"]) == ("stopped", "Dana Whitfield stopped it")
    assert service.running.what == ""


def test_stopping_a_round_partway_through_an_evaluation_starts_no_more_claims(
    api, play, monkeypatch
):
    play()
    worked = []

    def stops_after_two(claim_id):
        worked.append(claim_id)
        if len(worked) == 2:
            api.post("/api/rounds/1/stop", headers=as_("Dana"))
        return declines(claim_id)

    settings = api.get("/api/settings").json()["settings"]
    one = {**settings, "agents_at_once": 1}
    api.post("/api/settings", json=one, headers=as_("Dana"))
    monkeypatch.setattr(service, "claim_model", stops_after_two)
    post("/rounds", DANA)
    assert len(worked) == 2
    assert [r["status"] for r in evaluations(api)] == ["stopped"]
    assert get_round(api)["stage"] == "stopped"
    assert service.running.what == ""


def test_a_round_whose_improver_fails_is_stopped_with_the_reason(api, play):
    play()  # no replies, so the stub's first call fails
    post("/rounds", DANA)
    found = get_round(api)
    assert found["stage"] == "stopped"
    assert found["note"].startswith("The improver failed: ")
    assert service.running.what == ""


def test_a_round_with_no_proposal_finishes_with_no_version_tried(api, play):
    play(says("read_results"), AIMessage(content="Nothing to improve."))
    post("/rounds", DANA)
    found = get_round(api)
    assert (found["stage"], found["version"]) == ("finished", None)
    assert found["note"] == "Nothing to improve."


def test_run_evaluation_without_a_new_version_says_to_propose_one(api, play):
    stub = play(says("run_evaluation"), AIMessage(content="Done."))
    post("/rounds", DANA)
    assert "There's no new version" in tool_results(stub.seen[-1])[0]


def test_stopping_a_waiting_round_clears_its_saved_progress(api, play):
    play(change())
    post("/rounds", DANA)
    thread_id = improver_api.get_round_work(1)["thread_id"]
    assert saved(thread_id)
    post("/rounds/1/stop", {"thread_id": thread_id})
    assert saved(thread_id) == []


def test_a_waiting_round_survives_a_restart(api, play):
    play(says("read_results"), change())
    post("/rounds", DANA)
    # A new service marks what a stop left working, then finds the round waiting.
    with TestClient(service.app):
        time.sleep(0.2)
    assert get_round(api)["stage"] == "change_waiting"
    later = play(AIMessage(content="Stopping here."))
    post("/rounds/1/decision", APPROVE)
    assert tool_results(later.seen[0])[-1].startswith("Approved and saved")
    assert get_round(api)["stage"] == "finished"


def test_the_improvers_model_makes_one_tool_call_at_a_time(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "test")
    model = improver.improver_model()
    assert (model.model_name, model.reasoning_effort) == (LUNA, "medium")
    assert model.model_kwargs == {"parallel_tool_calls": False}
    monkeypatch.setenv("MODEL_NAME", "openrouter/free")
    free = improver.improver_model()
    assert (free.model_name, free.reasoning_effort) == ("openrouter/free", None)


def test_the_improvers_calls_are_capped_for_the_round(api, play, monkeypatch):
    monkeypatch.setattr(improver, "MODEL_CALL_LIMIT", 2)
    stub = play(*[says("read_results") for _ in range(5)])
    post("/rounds", DANA)
    assert len(stub.seen) == 2
    assert get_round(api)["stage"] == "finished"


def test_a_round_is_one_langfuse_session(monkeypatch):
    monkeypatch.setenv("LANGFUSE_PUBLIC_KEY", "pk-test")
    monkeypatch.setenv("LANGFUSE_SECRET_KEY", "sk-test")
    work = improver_api.RoundWork(
        round_id=3,
        thread_id="round-abc",
        recipe="",
        agents_at_once=25,
        first_evaluations=[],
    )
    config: Any = improver.round_config(work)
    assert config["metadata"]["langfuse_session_id"] == "round-3"
    assert config["configurable"] == {"thread_id": "round-abc"}
    assert main.OPENROUTER_BASE_URL.startswith("https://")


def test_the_improvers_instructions_wrap_its_recipe():
    text = improver.INSTRUCTIONS.format(recipe="1. Read {the} results.")
    assert "1. Read {the} results." in text
    assert "never names a claim" in text
    assert "claims manual" in text
