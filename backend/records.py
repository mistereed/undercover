"""UnderCover's business records in data/."""

import json
from pathlib import Path
from typing import Any

DATA = Path(__file__).parent.parent / "data"


def load(name: str) -> Any:
    """Read one JSON file from data/."""
    return json.loads((DATA / name).read_text(encoding="utf-8"))


def policy_wording() -> str:
    """Return the policy wording, the contract with the customer."""
    return (DATA / "policy_wording.md").read_text(encoding="utf-8")


PAYOUT_LIMIT: float = load("company.json")["payout_approval_limit"]
