import time
from datetime import datetime

import pytest
from langchain_core.exceptions import ModelRateLimitError
from langchain_core.messages import AIMessage
from sqlalchemy import select

from agent import dispatcher, harness
from agent.tests.conftest import FlakyModel, StubModel, only_waiting
from agent.tests.test_agent import stub, texts, thread_state
from agent.tests.test_costs import priced
from agent.tests.test_durable import attempts, stopped_after_reading_the_claim
from agent.tests.test_harness import act, decline_replies, declines, status
from backend import db


class SlowModel(StubModel):
    """A stub model that takes a moment over each reply, so claims overlap."""

    def _generate(self, *args, **kwargs):
        time.sleep(0.05)
        return super()._generate(*args, **kwargs)


class RateLimitedModel(StubModel):
    """A stub model that hits a rate limit on the calls numbered in `limited`."""

    limited: frozenset[int] = frozenset()
    calls: int = 0

    def _generate(self, *args, **kwargs):
        self.calls += 1
        if self.calls in self.limited:
            raise ModelRateLimitError("429 Too Many Requests")
        return super()._generate(*args, **kwargs)


def slow_decline(claim_id):
    return SlowModel(messages=iter(decline_replies(claim_id)))


def claim_models(**scripts):
    """Give each claim's agents their models in turn, such as CLM_1001=[fails()]."""
    lined_up = {k.replace("_", "-"): list(v) for k, v in scripts.items()}
    return lambda claim_id: lined_up[claim_id].pop(0)


def work(run_id):
    with db.engine().connect() as conn:
        query = select(db.claim_work).where(db.claim_work.c.run_id == run_id)
        return [dict(r) for r in conn.execute(query).mappings()]


def most_at_once(stretches):
    """The most claims at work at the same moment, from their recorded stretches."""
    events = []
    for s in stretches:
        start = datetime.fromisoformat(s["started_at"]).timestamp()
        events += [(start, 1), (start + s["seconds"], -1)]
    at_once = most = 0
    for _, change in sorted(events, key=lambda e: (e[0], e[1])):
        at_once += change
        most = max(most, at_once)
    return most


def latest(api):
    return api.get("/api/dispatches/latest").json()


def test_a_dispatch_works_no_more_than_n_claims_at_once_oldest_first(api):
    claim_ids = [f"CLM-10{n:02}" for n in range(1, 11)]
    only_waiting(*claim_ids)
    lines = dispatcher.dispatch(3, slow_decline)
    assert len(lines) == 10
    assert all(line.endswith("decline  $0.00  decided") for line in lines)
    detail = latest(api)
    run = detail["run"]
    assert (run["kind"], run["n"], run["status"]) == ("dispatch", 3, "finished")
    assert (run["model"], run["reasoning_effort"]) == ("openai/gpt-6-luna", "low")
    claims = api.get("/api/claims").json()
    submitted = {c["claim_id"]: c["submitted_on"] for c in claims}
    assert run["claim_ids"] == sorted(claim_ids, key=lambda c: submitted[c])
    assert most_at_once(work(run["run_id"])) == 3


def test_claims_in_progress_are_carried_on_first_and_a_resuming_claim_is_skipped(
    api,
):
    only_waiting("CLM-1001", "CLM-1002", "CLM-1003")
    with pytest.raises(KeyboardInterrupt):
        harness.start_one(
            "CLM-1003", StubModel(messages=stopped_after_reading_the_claim("CLM-1003"))
        )
    thread_id = api.get("/api/claims/CLM-1003").json()["thread_id"]
    api.post("/api/claims/CLM-1002/start", json={"thread_id": "being-resumed"})
    models = claim_models(
        CLM_1001=[declines("CLM-1001")],
        CLM_1003=[StubModel(messages=iter(decline_replies("CLM-1003")[1:]))],
    )
    dispatcher.dispatch(2, models, resuming={"CLM-1002"})
    assert latest(api)["run"]["claim_ids"] == ["CLM-1003", "CLM-1001"]
    claim = api.get("/api/claims/CLM-1003").json()
    assert claim["thread_id"] == thread_id
    assert claim["decision"]["decision"] == "decline"
    assert attempts("CLM-1003") == 0
    assert status(api, "CLM-1002") == "in_progress"


def test_a_rate_limit_waits_and_carries_on_as_the_same_attempt(api):
    only_waiting("CLM-1001")
    model = RateLimitedModel(
        messages=iter(decline_replies("CLM-1001")), limited=frozenset({2})
    )
    [line] = dispatcher.dispatch(1, lambda _: model)
    assert line == "CLM-1001  decline  $0.00  decided"
    claim = api.get("/api/claims/CLM-1001").json()
    assert attempts("CLM-1001") == 0
    reads = [t for t in texts(api, "CLM-1001") if t.startswith("get_claim {")]
    assert len(reads) == 1
    decisions = [t for t in texts(api, "CLM-1001") if t.startswith("record_decision {")]
    assert len(decisions) == 1
    assert thread_state("CLM-1001", claim["thread_id"]).next == ()


def test_a_claim_still_hitting_rate_limits_stays_in_progress_and_the_rest_finish(
    api,
):
    only_waiting("CLM-1001", "CLM-1002")
    limited = RateLimitedModel(
        messages=iter(decline_replies("CLM-1001")), limited=frozenset(range(2, 99))
    )
    models = claim_models(
        CLM_1001=[limited] * dispatcher.TRIES, CLM_1002=[declines("CLM-1002")]
    )
    lines = dispatcher.dispatch(2, models)
    assert sorted(lines) == [
        "CLM-1001  still in progress after repeated rate limits or timeouts;"
        " the next dispatch carries it on",
        "CLM-1002  decline  $0.00  decided",
    ]
    assert status(api, "CLM-1001") == "in_progress"
    assert attempts("CLM-1001") == 0
    detail = latest(api)
    assert detail["run"]["status"] == "finished"
    assert detail["summary"]["unfinished"] == ["CLM-1001"]


def test_a_failed_claim_is_tried_once_more_in_the_same_dispatch(api):
    only_waiting("CLM-1001", "CLM-1002", "CLM-1003")
    fails = FlakyModel(messages=iter([]), failures=99)
    models = claim_models(
        CLM_1001=[fails, declines("CLM-1001")],
        CLM_1002=[FlakyModel(messages=iter([]), failures=99), fails],
        CLM_1003=[declines("CLM-1003")],
    )
    dispatcher.dispatch(3, models)
    assert status(api, "CLM-1001") == "decided"
    assert attempts("CLM-1001") == 1
    assert status(api, "CLM-1002") == "needs_handler"
    assert status(api, "CLM-1003") == "decided"
    assert latest(api)["summary"]["left_for_handler"] == ["CLM-1002"]


def test_the_summary_cost_and_time_come_from_the_records(api):
    only_waiting("CLM-1001", "CLM-1002", "CLM-1003", "CLM-1004", "CLM-1005")
    refers = [
        act(
            "record_decision",
            claim_id="CLM-1004",
            decision="refer",
            payout=0,
            reason="The receipts are missing.",
            policy_section="9. General exclusions",
        ),
        AIMessage(content="Referred."),
    ]
    models = claim_models(
        CLM_1001=[stub("CLM-1001", 420, "Approved.")],
        CLM_1002=[stub("CLM-1002", 1250, "Waiting for sign-off.")],
        CLM_1003=[declines("CLM-1003")],
        CLM_1004=[
            StubModel(messages=iter([priced(refers[0], 1000, 50, 0.004), refers[1]]))
        ],
        CLM_1005=[FlakyModel(messages=iter([]), failures=99)] * 2,
    )
    dispatcher.dispatch(5, models)
    detail = latest(api)
    assert detail["summary"] == {
        "approved": 2,
        "declined": 1,
        "referred": 1,
        "awaiting_sign_off": [{"claim_id": "CLM-1002", "payout": 1250.0}],
        "left_for_handler": ["CLM-1005"],
        "unfinished": [],
    }
    assert detail["model_cost"] == pytest.approx(0.004)
    assert detail["seconds"] >= 0
    by_claim = {c["claim_id"]: c["status"] for c in detail["claims"]}
    assert by_claim == {
        "CLM-1001": "decided",
        "CLM-1002": "awaiting_sign_off",
        "CLM-1003": "decided",
        "CLM-1004": "decided",
        "CLM-1005": "needs_handler",
    }
    run_id = detail["run"]["run_id"]
    failed_attempts = [w for w in work(run_id) if w["claim_id"] == "CLM-1005"]
    assert len(failed_attempts) == 2


def test_a_dispatch_with_nothing_to_work_finishes_at_once(api):
    only_waiting()
    assert dispatcher.dispatch(3) == []
    detail = latest(api)
    assert detail["run"]["status"] == "finished"
    assert detail["claims"] == []


def test_there_is_no_dispatch_before_the_first(api):
    assert latest(api) is None


def test_a_dispatch_finishes_when_every_claim_hits_rate_limits(api):
    only_waiting("CLM-1001", "CLM-1008")
    lines = dispatcher.dispatch(
        2,
        lambda claim_id: RateLimitedModel(
            messages=iter(decline_replies(claim_id)), limited=frozenset(range(1, 100))
        ),
    )
    assert len(lines) == 2
    assert latest(api)["run"]["status"] == "finished"
