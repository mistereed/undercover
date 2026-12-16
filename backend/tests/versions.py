"""Versions and runs put straight into the database, for the tests."""

from sqlalchemy import insert, update

from backend import db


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


def set_run(run_id, **values):
    with db.engine().begin() as conn:
        conn.execute(update(db.runs).where(db.runs.c.run_id == run_id).values(**values))
