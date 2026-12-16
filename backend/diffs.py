"""What changed between two texts, worked out with difflib, as lines for the
dashboard."""

import difflib
from typing import Literal

from pydantic import BaseModel

CONTEXT = 3
KINDS = {"+": "added", "-": "removed", " ": "same", "@": "gap"}


class DiffLine(BaseModel):
    """One line of a change. A gap stands for lines left out, as they're the same."""

    kind: Literal["added", "removed", "same", "gap"]
    text: str


def diff(old: str, new: str) -> list[DiffLine]:
    """Return the lines that changed, each with a few lines around it."""
    lines = difflib.unified_diff(
        old.splitlines(), new.splitlines(), lineterm="", n=CONTEXT
    )
    return [
        DiffLine.model_validate(
            {
                "kind": KINDS[line[0]],
                "text": "" if line.startswith("@") else line[1:],
            }
        )
        for line in list(lines)[2:]
    ]
