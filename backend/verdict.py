"""Our rule for a new version of the claim agent: keep it or roll it back, from its
held-out scores against the current version's, in the style of our team's lab
(labs/week2day5.ipynb)."""

from pydantic import BaseModel

from backend.scoring import VersionScores
from backend.settings import Settings

RULE = (
    "A new version is kept when it meets the objectives on the held-out set, at least"
    " one measure improves by more than its noise and none gets worse by more than its"
    " tolerance. Accuracy and the grade compare as differences, and cost and time per"
    " claim as fractions of the current version's."
)
NAMES = {
    "accuracy": "accuracy",
    "grade": "the grade",
    "cost_per_claim": "cost per claim",
    "seconds_per_claim": "time per claim",
}
NO_GRADE = "None of its held-out claims were graded"


class Verdict(BaseModel):
    kept: bool
    why: str


def gains(new: VersionScores, old: VersionScores) -> dict[str, float]:
    """How far each measure moved, with a gain above zero: accuracy and the grade as
    differences, cost and time per claim as fractions of the old value. A measure the
    old version doesn't have is left out."""
    moved = {"accuracy": new.accuracy - old.accuracy}
    if new.grade is not None and old.grade is not None:
        moved["grade"] = new.grade - old.grade
    for name in ("cost_per_claim", "seconds_per_claim"):
        before = getattr(old, name)
        if before:
            moved[name] = (before - getattr(new, name)) / before
    return {name: round(gain, 6) for name, gain in moved.items()}


def listed(names: list[str]) -> str:
    """Name some measures in a sentence."""
    words = [NAMES[name] for name in names]
    return " and ".join([", ".join(words[:-1]), words[-1]] if words[1:] else words)


def verdict(new: VersionScores, old: VersionScores, settings: Settings) -> Verdict:
    """Decide whether to keep a new version, and say why."""
    if new.grade is None:
        return Verdict(kept=False, why=NO_GRADE)
    floors = settings.objectives
    missed = [
        name
        for name in ("accuracy", "grade")
        if getattr(new, name) < getattr(floors, name)
    ]
    moved = gains(new, old)
    worse = [n for n, gain in moved.items() if -gain > getattr(settings.tolerance, n)]
    better = [n for n, gain in moved.items() if gain > getattr(settings.noise, n)]
    if missed:
        return Verdict(kept=False, why=f"It missed the objective on {listed(missed)}")
    if worse:
        why = f"It did worse on {listed(worse)}, by more than the tolerance"
        return Verdict(kept=False, why=why)
    if not better:
        return Verdict(kept=False, why="No measure improved by more than the noise")
    return Verdict(kept=True, why=f"It improved {listed(better)}")
