import pytest

from backend.scoring import VersionScores
from backend.settings import first_settings
from backend.verdict import verdict

# The lab's objectives: accuracy 0.6 and a grade of 1.0. Noise: 0.1, 0.15, 15% and
# 15%. Tolerance: 0.1, 0.15, 100% and 25%.
SETTINGS = first_settings()


def scores(accuracy=0.7, grade: float | None = 1.5, cost=0.001, seconds=40.0):
    return VersionScores(
        runs=2,
        decision_accuracy=accuracy,
        accuracy=accuracy,
        grade=grade,
        cost_per_claim=cost,
        seconds_per_claim=seconds,
    )


@pytest.mark.parametrize(
    ("new", "why"),
    [
        (scores(accuracy=0.82), "It improved accuracy"),
        (scores(grade=1.66), "It improved the grade"),
        (scores(cost=0.00084), "It improved cost per claim"),
        (scores(seconds=33), "It improved time per claim"),
        (
            scores(accuracy=0.82, grade=1.7, cost=0.0005),
            "It improved accuracy, the grade and cost per claim",
        ),
        # Accuracy falls by exactly the tolerance, and cost doubles: both still pass.
        (scores(accuracy=0.6, grade=1.7, cost=0.002), "It improved the grade"),
    ],
)
def test_a_version_is_kept(new, why):
    given = verdict(new, scores(), SETTINGS)
    assert (given.kept, given.why) == (True, why)


@pytest.mark.parametrize(
    ("new", "why"),
    [
        (
            scores(accuracy=0.9, cost=0.0021),
            "It did worse on cost per claim, by more than the tolerance",
        ),
        (
            scores(accuracy=0.9, seconds=51),
            "It did worse on time per claim, by more than the tolerance",
        ),
        (
            scores(accuracy=0.9, grade=1.34),
            "It did worse on the grade, by more than the tolerance",
        ),
        (scores(accuracy=0.9, grade=0.98), "It missed the objective on the grade"),
        (
            scores(accuracy=0.58, grade=0.9),
            "It missed the objective on accuracy and the grade",
        ),
        (scores(accuracy=0.9, grade=None), "None of its held-out claims were graded"),
        # Each measure moves by exactly its noise, which isn't enough.
        (
            scores(accuracy=0.8, grade=1.65, cost=0.00085, seconds=34),
            "No measure improved by more than the noise",
        ),
        (scores(), "No measure improved by more than the noise"),
    ],
)
def test_a_version_is_rolled_back(new, why):
    given = verdict(new, scores(), SETTINGS)
    assert (given.kept, given.why) == (False, why)


def test_a_current_version_with_no_grade_is_compared_on_the_rest():
    given = verdict(scores(accuracy=0.82), scores(grade=None), SETTINGS)
    assert (given.kept, given.why) == (True, "It improved accuracy")
