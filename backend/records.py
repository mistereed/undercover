"""UnderCover's business records in data/."""

import json
import re
from pathlib import Path
from typing import Any

DATA = Path(__file__).parent.parent / "data"
DOCUMENTS = {
    "policy_wording": "policy_wording.md",
    "claims_manual": "claims_manual.md",
}
SECTION_HEADING = re.compile(r"^## (\d+)\. (.+)$", re.MULTILINE)


def load(name: str) -> Any:
    """Read one JSON file from data/."""
    return json.loads((DATA / name).read_text(encoding="utf-8"))


def policy_wording() -> str:
    """Return the policy wording, the contract with the customer."""
    return (DATA / "policy_wording.md").read_text(encoding="utf-8")


def sections(document: str) -> list[tuple[int, str, str]]:
    """Split a document into its numbered sections: number, title and text."""
    text = (DATA / DOCUMENTS[document]).read_text(encoding="utf-8")
    headings = list(SECTION_HEADING.finditer(text))
    ends = [h.start() for h in headings[1:]] + [len(text)]
    return [
        (int(h.group(1)), h.group(2), text[h.start() : end].strip())
        for h, end in zip(headings, ends, strict=True)
    ]


PAYOUT_LIMIT: float = load("company.json")["payout_approval_limit"]
