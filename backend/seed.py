"""Reset the database to UnderCover's records: every claim in the queue waiting."""

import json

from sqlalchemy import Connection, insert, inspect, text

from backend import db
from backend.records import load

CHECKPOINT_TABLES = ["checkpoint_writes", "checkpoint_blobs", "checkpoints"]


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
    """Create the tables and load the queue, policies, customers and handlers."""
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
                    "can_approve_over_limit": h["can_approve_over_limit"],
                }
                for h in load("handlers.json")
            ],
        )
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
                    "record": json.dumps({k: v for k, v in c.items() if k != "status"}),
                    "status": "waiting",
                    "attempts": 0,
                }
                for position, c in enumerate(load("claims.json"))
            ],
        )


def seed_if_missing() -> None:
    """Seed the database if it has no claims table yet."""
    with db.engine().connect() as conn:
        missing = not inspect(conn).has_table("claims")
    if missing:
        seed()


if __name__ == "__main__":
    seed()
    print(f"Seeded {db.engine().url.render_as_string(hide_password=True)}")
