import pytest

from backend import auth, judge
from backend.tests.sign_in import PublicKeys


def no_judge(_):
    raise ConnectionError("The judge can't be reached in tests.")


@pytest.fixture(autouse=True)
def _no_outside_services(monkeypatch):
    """Tests run on SQLite with no network: no Supabase, no Langfuse, no agent's
    service on port 8002 to tell about a sign-off, sign-ins checked with the tests'
    own key, and a judge that can't be reached."""
    for name in (
        "DATABASE_URL",
        "LANGFUSE_PUBLIC_KEY",
        "LANGFUSE_SECRET_KEY",
        "MODEL_NAME",
    ):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("UNDERCOVER_AGENT", "http://127.0.0.1:9")
    monkeypatch.setattr(auth, "public_keys", PublicKeys)
    monkeypatch.setattr(judge, "ask", no_judge)
