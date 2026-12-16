"""The UnderCover database: Postgres on Supabase when DATABASE_URL is set, else SQLite.

The tables are defined once here, and every query is written once in SQLAlchemy Core,
so the same code runs on both. On Postgres our tables live in the `undercover` schema,
set as the connection's search path, so no query names it.
"""

import asyncio
import os
from collections.abc import AsyncIterator, Iterator
from datetime import UTC, datetime
from functools import cache
from pathlib import Path
from typing import Annotated, Any
from weakref import WeakKeyDictionary

from fastapi import Depends
from sqlalchemy import (
    Boolean,
    Column,
    Connection,
    Engine,
    Float,
    ForeignKey,
    Integer,
    MetaData,
    Table,
    Text,
    create_engine,
    event,
)

DEFAULT_PATH = Path(__file__).parent / "undercover.db"
SCHEMA = "undercover"
POOL_SIZE = 4
POOL_RECYCLE_SECONDS = 300
POOL_WAIT_SECONDS = 120

# Turns with the connections, for each event loop. The server has one; the tests many.
turns: WeakKeyDictionary[asyncio.AbstractEventLoop, asyncio.Semaphore] = (
    WeakKeyDictionary()
)

metadata = MetaData()

customers = Table(
    "customers",
    metadata,
    Column("customer_id", Text, primary_key=True),
    Column("name", Text, nullable=False),
    Column("record", Text, nullable=False),
)

policies = Table(
    "policies",
    metadata,
    Column("policy_id", Text, primary_key=True),
    Column("record", Text, nullable=False),
)

handlers = Table(
    "handlers",
    metadata,
    Column("handler_id", Text, primary_key=True),
    Column("name", Text, nullable=False),
    Column("role", Text, nullable=False),
    Column("email", Text, nullable=False, unique=True),
    Column("can_approve_over_limit", Boolean, nullable=False),
)

setting_changes = Table(
    "setting_changes",
    metadata,
    Column("change_id", Integer, primary_key=True, autoincrement=True),
    Column("handler_id", Text, ForeignKey("handlers.handler_id")),
    Column("at", Text, nullable=False),
    Column("record", Text, nullable=False),
)

configurations = Table(
    "configurations",
    metadata,
    Column("version", Integer, primary_key=True),
    Column("based_on", Integer, ForeignKey("configurations.version")),
    Column("instructions", Text, nullable=False),
    Column("model", Text, nullable=False),
    Column("reasoning_effort", Text, nullable=False),
    Column("reason", Text, nullable=False),
    Column("proposed_by", Text, nullable=False),
    Column("approver_id", Text, ForeignKey("handlers.handler_id")),
    Column("created_at", Text, nullable=False),
    Column("round_id", Integer),
    Column("state", Text, nullable=False),
)

recipes = Table(
    "recipes",
    metadata,
    Column("version", Integer, primary_key=True),
    Column("recipe", Text, nullable=False),
    Column("reason", Text, nullable=False),
    Column("proposed_by", Text, nullable=False),
    Column("approver_id", Text, ForeignKey("handlers.handler_id")),
    Column("created_at", Text, nullable=False),
    Column("round_id", Integer),
)

claims = Table(
    "claims",
    metadata,
    Column("claim_id", Text, primary_key=True),
    Column("position", Integer, nullable=False),
    Column("policy_id", Text, ForeignKey("policies.policy_id"), nullable=False),
    Column("customer_id", Text, ForeignKey("customers.customer_id"), nullable=False),
    Column("claim_type", Text, nullable=False),
    Column("submitted_on", Text, nullable=False),
    Column("amount_claimed", Float, nullable=False),
    Column("record", Text, nullable=False),
    Column("status", Text, nullable=False),
    Column("decision", Text),
    Column("payout", Float),
    Column("reason", Text),
    Column("policy_section", Text),
    Column("approval_limit", Float),
    Column("decided_at", Text),
    Column("attempts", Integer, nullable=False, default=0),
    Column("thread_id", Text),
    Column("signed_off_by", Text, ForeignKey("handlers.handler_id")),
    Column("signed_off_at", Text),
    Column("source_claim_id", Text),
    Column("evaluation_id", Integer, ForeignKey("runs.run_id")),
)

steps = Table(
    "steps",
    metadata,
    Column("step_id", Integer, primary_key=True, autoincrement=True),
    Column("claim_id", Text, ForeignKey("claims.claim_id"), nullable=False),
    Column("kind", Text, nullable=False),
    Column("text", Text, nullable=False),
    Column("at", Text, nullable=False),
)

payments = Table(
    "payments",
    metadata,
    Column("claim_id", Text, ForeignKey("claims.claim_id"), primary_key=True),
    Column("amount", Float, nullable=False),
    Column("signed_off_by", Text, ForeignKey("handlers.handler_id")),
    Column("signed_off_at", Text),
    Column("paid_at", Text, nullable=False),
)

rounds = Table(
    "rounds",
    metadata,
    Column("round_id", Integer, primary_key=True, autoincrement=True),
    Column("thread_id", Text, nullable=False),
    Column("recipe_version", Integer, ForeignKey("recipes.version"), nullable=False),
    Column(
        "base_version",
        Integer,
        ForeignKey("configurations.version"),
        nullable=False,
    ),
    Column("settings", Text, nullable=False),
    Column("stage", Text, nullable=False),
    Column("progress", Integer),
    Column("stage_at", Text, nullable=False),
    Column("proposal", Text),
    Column("version", Integer, ForeignKey("configurations.version")),
    Column("held_out_before", Text),
    Column("held_out_after", Text),
    Column("kept", Boolean),
    Column("why", Text),
    Column("note", Text),
    Column("started_by", Text, ForeignKey("handlers.handler_id"), nullable=False),
    Column("started_at", Text, nullable=False),
    Column("finished_at", Text),
)

round_decisions = Table(
    "round_decisions",
    metadata,
    Column("decision_id", Integer, primary_key=True, autoincrement=True),
    Column("round_id", Integer, ForeignKey("rounds.round_id"), nullable=False),
    Column("proposal", Text, nullable=False),
    Column("approved", Boolean, nullable=False),
    Column("reason", Text, nullable=False),
    Column("handler_id", Text, ForeignKey("handlers.handler_id"), nullable=False),
    Column("at", Text, nullable=False),
)

improver_calls = Table(
    "improver_calls",
    metadata,
    Column("call_id", Integer, primary_key=True, autoincrement=True),
    Column("round_id", Integer, ForeignKey("rounds.round_id"), nullable=False),
    Column("input_tokens", Integer, nullable=False),
    Column("output_tokens", Integer, nullable=False),
    Column("cost", Float, nullable=False),
    Column("at", Text, nullable=False),
)

runs = Table(
    "runs",
    metadata,
    Column("run_id", Integer, primary_key=True, autoincrement=True),
    Column("kind", Text, nullable=False),
    Column("n", Integer, nullable=False),
    Column("model", Text, nullable=False),
    Column("reasoning_effort", Text, nullable=False),
    Column(
        "config_version",
        Integer,
        ForeignKey("configurations.version"),
        nullable=False,
    ),
    Column("round_id", Integer, ForeignKey("rounds.round_id")),
    Column("eval_set", Text),
    Column("tiny", Boolean),
    Column("status", Text, nullable=False),
    Column("started_at", Text, nullable=False),
    Column("finished_at", Text),
)

run_claims = Table(
    "run_claims",
    metadata,
    Column("run_id", Integer, ForeignKey("runs.run_id"), primary_key=True),
    Column("claim_id", Text, ForeignKey("claims.claim_id"), primary_key=True),
    Column("position", Integer, nullable=False),
)

labelled_claims = Table(
    "labelled_claims",
    metadata,
    Column("claim_id", Text, primary_key=True),
    Column("eval_set", Text, nullable=False),
    Column("position", Integer, nullable=False),
    Column("tiny", Boolean, nullable=False),
    Column("record", Text, nullable=False),
)

handler_decisions = Table(
    "handler_decisions",
    metadata,
    Column("claim_id", Text, primary_key=True),
    Column("decision", Text, nullable=False),
    Column("payout", Float, nullable=False),
    Column("reason", Text, nullable=False),
    Column("reference", Text, nullable=False),
    Column("record", Text, nullable=False),
)

grades = Table(
    "grades",
    metadata,
    Column("claim_id", Text, ForeignKey("claims.claim_id"), primary_key=True),
    Column("run_id", Integer, ForeignKey("runs.run_id"), nullable=False),
    Column("grade", Float, nullable=False),
    Column("letter", Text, nullable=False),
    Column("same_grounds", Float, nullable=False),
    Column("same_section", Float, nullable=False),
    Column("cost", Float, nullable=False),
)

model_calls = Table(
    "model_calls",
    metadata,
    Column("call_id", Integer, primary_key=True, autoincrement=True),
    Column("claim_id", Text, ForeignKey("claims.claim_id"), nullable=False),
    Column("run_id", Integer, ForeignKey("runs.run_id")),
    Column("input_tokens", Integer, nullable=False),
    Column("output_tokens", Integer, nullable=False),
    Column("cost", Float, nullable=False),
    Column("at", Text, nullable=False),
)

claim_work = Table(
    "claim_work",
    metadata,
    Column("work_id", Integer, primary_key=True, autoincrement=True),
    Column("claim_id", Text, ForeignKey("claims.claim_id"), nullable=False),
    Column("run_id", Integer, ForeignKey("runs.run_id")),
    Column("started_at", Text, nullable=False),
    Column("seconds", Float, nullable=False),
)


def path() -> Path:
    """Return the SQLite database's path, from UNDERCOVER_DB or the default."""
    return Path(os.getenv("UNDERCOVER_DB", str(DEFAULT_PATH)))


def url() -> str:
    """Return the database's URL: Supabase from DATABASE_URL, or the SQLite file."""
    database_url = os.getenv("DATABASE_URL")
    if database_url:
        return database_url.replace("postgresql://", "postgresql+psycopg://", 1)
    return f"sqlite:///{path()}"


def is_postgres(conn: Connection) -> bool:
    """Say whether a connection is to Postgres."""
    return conn.dialect.name == "postgresql"


def foreign_keys_on(dbapi_connection: Any, _: Any) -> None:
    """SQLite checks foreign keys only when asked, on each connection."""
    dbapi_connection.execute("PRAGMA foreign_keys = ON")


@cache
def engine_for(database_url: str) -> Engine:
    """Make one engine for a database, with at most four connections on Postgres. A
    request waits for a free connection rather than fail, as 25 claim agents can be
    calling at once."""
    if database_url.startswith("sqlite"):
        sqlite = create_engine(
            database_url, connect_args={"check_same_thread": False, "timeout": 10}
        )
        event.listen(sqlite, "connect", foreign_keys_on)
        return sqlite
    return create_engine(
        database_url,
        pool_size=POOL_SIZE,
        max_overflow=0,
        pool_recycle=POOL_RECYCLE_SECONDS,
        pool_timeout=POOL_WAIT_SECONDS,
        connect_args={"options": f"-c search_path={SCHEMA}"},
    )


def engine() -> Engine:
    """Return the engine for the database in this environment."""
    return engine_for(url())


async def turn() -> AsyncIterator[None]:
    """Wait for a turn without holding a worker thread. Requests that waited in the
    pool could take every thread, and leave none for those with a connection."""
    loop = asyncio.get_running_loop()
    async with turns.setdefault(loop, asyncio.Semaphore(POOL_SIZE)):
        yield


Turn = Annotated[None, Depends(turn, scope="function")]


def session(_: Turn) -> Iterator[Connection]:
    """Yield a connection that commits on success and rolls back on an error."""
    with engine().begin() as conn:
        yield conn


def reading(_: Turn) -> Iterator[Connection]:
    """Yield a connection for reads only, with no transaction: on Supabase each
    BEGIN and COMMIT is a round trip."""
    with engine().execution_options(isolation_level="AUTOCOMMIT").connect() as conn:
        yield conn


Conn = Annotated[Connection, Depends(session, scope="function")]
Reader = Annotated[Connection, Depends(reading, scope="function")]


def now() -> str:
    """Return the current time in UTC, to the second."""
    return datetime.now(UTC).isoformat(timespec="seconds")
