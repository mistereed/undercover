"""Scoring an evaluation against the handlers' decisions, with the measures from our
team's labs (labs/week2day4.ipynb): decision accuracy, accuracy, the cost of mistakes
and the straight-through rate, with the model cost and time."""

from dataclasses import dataclass

from pydantic import BaseModel

WRONGFUL_DECLINE = 1500.0
NEEDLESS_REFERRAL = 50.0
PAYOUT_TOLERANCE = 1.0


@dataclass(frozen=True)
class Answer:
    """A decision on a claim and its payout."""

    decision: str
    payout: float


@dataclass(frozen=True)
class Scored:
    """One claim of an evaluation: the agent's answer, the handler's, and what the
    agent's work on it cost and took."""

    agent: Answer
    handler: Answer
    model_cost: float
    seconds: float
    grade: float | None


class Measures(BaseModel):
    decision_accuracy: float
    accuracy: float
    cost_of_mistakes: float
    straight_through: float
    grade: float | None
    model_cost_per_claim: float
    seconds_per_claim: float
    seconds: float


def agent_answer(decision: str | None, payout: float | None) -> Answer:
    """The agent's answer on a claim; a claim it didn't decide counts as a referral."""
    if decision is None:
        return Answer("refer", 0.0)
    return Answer(decision, payout or 0.0)


def is_right(agent: Answer, handler: Answer) -> bool:
    """The decision matches the handler's and the payout is within a dollar."""
    return (
        agent.decision == handler.decision
        and abs(agent.payout - handler.payout) <= PAYOUT_TOLERANCE
    )


def mistake_cost(agent: Answer, handler: Answer) -> float:
    """What the agent's answer costs UnderCover, against the handler's decision: a
    wrong amount on a right approval costs the difference, a wrongful decline $1,500,
    a wrongful approval its payout, paid or not, and a needless referral $50."""
    if agent.decision == handler.decision:
        if agent.decision == "approve":
            return abs(agent.payout - handler.payout)
        return 0.0
    if agent.decision == "decline":
        return WRONGFUL_DECLINE
    if agent.decision == "approve":
        return agent.payout
    return NEEDLESS_REFERRAL


def mean(values: list[float]) -> float:
    """The average, or 0 when there's nothing to average."""
    return sum(values) / len(values) if values else 0.0


def average_grade(grades: list[float | None]) -> float | None:
    """The average of the grades given, or none when nothing was graded."""
    given = [g for g in grades if g is not None]
    return mean(given) if given else None


class VersionScores(BaseModel):
    """A version's scores on one labelled set: the averages over its runs."""

    runs: int
    decision_accuracy: float
    accuracy: float
    grade: float | None
    cost_per_claim: float
    seconds_per_claim: float


def average_scores(runs: list[Measures]) -> VersionScores | None:
    """Average a version's whole-set runs, or none when it has had none."""
    if not runs:
        return None
    return VersionScores(
        runs=len(runs),
        decision_accuracy=mean([m.decision_accuracy for m in runs]),
        accuracy=mean([m.accuracy for m in runs]),
        grade=average_grade([m.grade for m in runs]),
        cost_per_claim=mean([m.model_cost_per_claim for m in runs]),
        seconds_per_claim=mean([m.seconds_per_claim for m in runs]),
    )


def measures(claims: list[Scored], seconds: float) -> Measures:
    """The measures for a whole evaluation, with the time it took."""
    return Measures(
        decision_accuracy=mean(
            [float(c.agent.decision == c.handler.decision) for c in claims]
        ),
        accuracy=mean([float(is_right(c.agent, c.handler)) for c in claims]),
        cost_of_mistakes=sum(mistake_cost(c.agent, c.handler) for c in claims),
        straight_through=mean([float(c.agent.decision != "refer") for c in claims]),
        grade=average_grade([c.grade for c in claims]),
        model_cost_per_claim=mean([c.model_cost for c in claims]),
        seconds_per_claim=mean([c.seconds for c in claims]),
        seconds=seconds,
    )
