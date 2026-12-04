"""Reset the database to UnderCover's records: every claim in the queue waiting."""

import json

from backend import db
from backend.records import load

INSERT_CLAIM = """
INSERT INTO claims (claim_id, position, policy_id, customer_id, claim_type,
                    submitted_on, amount_claimed, record, status)
VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'waiting')
"""


def seed() -> None:
    """Create the tables and load the queue, policies, customers and handlers."""
    conn = db.connect()
    with conn:
        conn.execute("PRAGMA journal_mode = WAL")
        conn.executescript(db.SCHEMA)
        conn.executemany(
            "INSERT INTO customers VALUES (?, ?, ?)",
            [
                (c["customer_id"], c["name"], json.dumps(c))
                for c in load("customers.json")
            ],
        )
        conn.executemany(
            "INSERT INTO policies VALUES (?, ?)",
            [(p["policy_id"], json.dumps(p)) for p in load("policies.json")],
        )
        conn.executemany(
            "INSERT INTO handlers VALUES (?, ?, ?, ?)",
            [
                (h["handler_id"], h["name"], h["role"], h["can_approve_over_limit"])
                for h in load("handlers.json")
            ],
        )
        conn.executemany(
            INSERT_CLAIM,
            [
                (
                    c["claim_id"],
                    position,
                    c["policy_id"],
                    c["customer_id"],
                    c["claim_type"],
                    c["submitted_on"],
                    c["amount_claimed"],
                    json.dumps({k: v for k, v in c.items() if k != "status"}),
                )
                for position, c in enumerate(load("claims.json"))
            ],
        )
    conn.close()


def seed_if_missing() -> None:
    """Seed the database if it doesn't exist yet."""
    if not db.path().exists():
        seed()


if __name__ == "__main__":
    seed()
    print(f"Seeded {db.path()}")
