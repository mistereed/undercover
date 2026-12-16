"""Versions and runs put straight into the database, for the tests."""

from sqlalchemy import insert, update

from backend import db
from backend.settings import first_settings


def add_version(version, state="under_test", **values):
    """Add a version of the configuration; a current one takes over from the last."""
    with db.engine().begin() as conn:
        if state == "current":
            conn.execute(
                update(db.configurations)
                .where(db.configurations.c.state == "current")
                .values(state="kept")
            )
        conn.execute(
            insert(db.configurations).values(
                {
                    "version": version,
                    "based_on": 1,
                    "instructions": f"Instructions {version}.",
                    "model": "openai/gpt-6-luna",
                    "reasoning_effort": "medium",
                    "reason": "To fix the misses.",
                    "proposed_by": "The improver in round 1",
                    "approver_id": "HND-01",
                    "created_at": db.now(),
                    "round_id": 1,
                    "state": state,
                }
                | values
            )
        )


def add_round(**values):
    """Add a round that is open, or has finished, and return its id."""
    with db.engine().begin() as conn:
        return conn.execute(
            insert(db.rounds)
            .values(
                {
                    "thread_id": "round-test",
                    "recipe_version": 1,
                    "base_version": 1,
                    "settings": first_settings().model_dump_json(),
                    "stage": "improver_working",
                    "stage_at": db.now(),
                    "started_by": "HND-01",
                    "started_at": db.now(),
                }
                | values
            )
            .returning(db.rounds.c.round_id)
        ).scalar_one()


def set_run(run_id, **values):
    with db.engine().begin() as conn:
        conn.execute(update(db.runs).where(db.runs.c.run_id == run_id).values(**values))
