import pytest
from fastapi.testclient import TestClient
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel

from agent import main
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


def call(name, args, call_id):
    return {"name": name, "args": args, "id": call_id}


@pytest.fixture
def api(tmp_path, monkeypatch) -> TestClient:
    monkeypatch.setenv("UNDERCOVER_DB", str(tmp_path / "test.db"))
    seed()
    monkeypatch.setattr(main, "backend", lambda: TestClient(app))
    monkeypatch.setattr(main, "RETRY_DELAY", 0)
    return TestClient(app)
