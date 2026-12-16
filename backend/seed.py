"""Reset the database to UnderCover's records: every claim in the queue waiting, and
the two labelled sets with the handlers' decisions, for evaluations."""

import json
from typing import Any

from sqlalchemy import Connection, insert, inspect, text

from backend import db
from backend.configurations import store_first_versions
from backend.records import load
from backend.settings import first_settings, record_settings

CHECKPOINT_TABLES = ["checkpoint_writes", "checkpoint_blobs", "checkpoints"]
LABELLED_SETS = {
    "evaluation": ("claims.json", "evals/decisions.json"),
    "held_out": ("evals/held_out_claims.json", "evals/held_out_decisions.json"),
}


def claim_record(claim: dict[str, Any]) -> str:
    """A claim's record as the agent reads it, without its status in data/."""
    return json.dumps({k: v for k, v in claim.items() if k != "status"})


def store_labelled_sets(conn: Connection) -> None:
    """Store both labelled sets and the handlers' decisions, out of the queue. Only
    an evaluation's copies and its scores read them."""
    for eval_set, (claims_file, decisions_file) in LABELLED_SETS.items():
        decisions = {d["claim_id"]: d for d in load(decisions_file)}
        conn.execute(
            insert(db.labelled_claims),
            [
                {
                    "claim_id": c["claim_id"],
                    "eval_set": eval_set,
                    "position": position,
                    "tiny": decisions[c["claim_id"]]["tiny"],
                    "record": claim_record(c),
                }
                for position, c in enumerate(load(claims_file))
            ],
        )
        conn.execute(
            insert(db.handler_decisions),
            [
                {
                    "claim_id": d["claim_id"],
                    "decision": d["decision"],
                    "payout": d["payout"],
                    "reason": d["reason"],
                    "reference": d["reference"],
                    "record": json.dumps(d),
                }
                for d in decisions.values()
            ],
        )


def create_tables(conn: Connection) -> None:
    """Drop and create our tables, in their own schema on Postgres, and empty the
    agent's saved threads so none survives a reseed."""
    if db.is_postgres(conn):
        conn.execute(text(f"CREATE SCHEMA IF NOT EXISTS {db.SCHEMA}"))
        for table in CHECKPOINT_TABLES:
            if inspect(conn).has_table(table):
                conn.execute(text(f"DELETE FROM {table}"))  # noqa: S608 - our names
    db.metadata.drop_all(conn)
    db.metadata.create_all(conn)


def seed() -> None:
    """Create the tables and load the queue, policies, customers, handlers,
    settings, the first configuration and recipe, and the labelled sets."""
    with db.engine().begin() as conn:
        create_tables(conn)
        conn.execute(
            insert(db.customers),
            [
                {
                    "customer_id": c["customer_id"],
                    "name": c["name"],
                    "record": json.dumps(c),
                }
                for c in load("customers.json")
            ],
        )
        conn.execute(
            insert(db.policies),
            [
                {"policy_id": p["policy_id"], "record": json.dumps(p)}
                for p in load("policies.json")
            ],
        )
        conn.execute(
            insert(db.handlers),
            [
                {
                    "handler_id": h["handler_id"],
                    "name": h["name"],
                    "role": h["role"],
                    "email": h["email"],
                    "can_approve_over_limit": h["can_approve_over_limit"],
                }
                for h in load("handlers.json")
            ],
        )
        record_settings(conn, first_settings(), None)
        store_first_versions(conn)
        conn.execute(
            insert(db.claims),
            [
                {
                    "claim_id": c["claim_id"],
                    "position": position,
                    "policy_id": c["policy_id"],
                    "customer_id": c["customer_id"],
                    "claim_type": c["claim_type"],
                    "submitted_on": c["submitted_on"],
                    "amount_claimed": c["amount_claimed"],
                    "record": claim_record(c),
                    "status": "waiting",
                    "attempts": 0,
                }
                for position, c in enumerate(load("claims.json"))
            ],
        )
        store_labelled_sets(conn)


def seed_if_missing() -> None:
    """Seed the database if it has no claims table yet."""
    with db.engine().connect() as conn:
        missing = not inspect(conn).has_table("claims")
    if missing:
        seed()


if __name__ == "__main__":
    seed()
    print(f"Seeded {db.engine().url.render_as_string(hide_password=True)}")
