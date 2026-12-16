import threading
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from sqlalchemy import update

from agent import dispatcher, graph, main, service, tools
from backend import db
from backend.main import app
from backend.seed import seed


class StubModel(GenericFakeChatModel):
    """A chat model that gives scripted replies in place of a real model."""

    def bind_tools(self, tools, **kwargs):
        return self


class FlakyModel(StubModel):
    """A stub model whose first calls fail, as a provider's sometimes do."""

    failures: int = 1

    def _generate(self, *args, **kwargs):
        if self.failures:
            self.failures -= 1
            raise TimeoutError("The model timed out.")
        return super()._generate(*args, **kwargs)


def only_waiting(*claim_ids):
    """Leave only these claims waiting; the rest of the queue counts as decided."""
    with db.engine().begin() as conn:
        conn.execute(
            update(db.claims)
            .where(db.claims.c.claim_id.not_in(claim_ids))
            .values(status="decided")
        )


def in_run(run_id, round_id=None):
    """A run on version 1, for a claim agent to work a claim in."""
    built_from = main.Configuration(
        version=1,
        instructions="Work the claim.",
        model="openai/gpt-6-luna",
        reasoning_effort="low",
    )
    return main.Run(run_id=run_id, round_id=round_id, built_from=built_from)


def call(name, args, call_id):
    return {"name": name, "args": args, "id": call_id}


@pytest.fixture
def api(tmp_path, monkeypatch) -> Iterator[TestClient]:
    monkeypatch.setenv("UNDERCOVER_DB", str(tmp_path / "test.db"))
    seed()
    monkeypatch.setattr(tools, "backend", lambda: TestClient(app))
    monkeypatch.setattr(graph, "RETRY_DELAY", 0)
    monkeypatch.setattr(dispatcher, "RETRY_DELAY", 0)
    graph.memory.cache_clear()
    yield TestClient(app)
    for thread in threading.enumerate():
        if thread.name == service.LEFTOVERS:
            thread.join()
    graph.memory.cache_clear()
