import pytest


@pytest.fixture(autouse=True)
def _no_outside_services(monkeypatch):
    """Tests run on SQLite with no network: no Supabase and no Langfuse."""
    for name in ("DATABASE_URL", "LANGFUSE_PUBLIC_KEY", "LANGFUSE_SECRET_KEY"):
        monkeypatch.delenv(name, raising=False)
