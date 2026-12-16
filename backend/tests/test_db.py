import asyncio

import httpx
from anyio import to_thread
from sqlalchemy import create_engine

from backend import db
from backend.main import app

THREADS = 6
AT_ONCE = 40


def test_more_requests_than_threads_take_turns_with_the_connections(
    client, monkeypatch
):
    """As on Supabase: four connections, and more requests than worker threads."""
    four = create_engine(
        db.url(), pool_size=db.POOL_SIZE, max_overflow=0, pool_timeout=2
    )
    monkeypatch.setattr(db, "engine", lambda: four)

    async def ask_all() -> list[httpx.Response]:
        to_thread.current_default_thread_limiter().total_tokens = THREADS
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport, base_url="http://backend"
        ) as backend:
            return await asyncio.gather(
                *(backend.get("/api/claims/CLM-1001") for _ in range(AT_ONCE))
            )

    answers = asyncio.run(ask_all())
    assert [a.status_code for a in answers] == [200] * AT_ONCE
