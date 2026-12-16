"""The judge: Jev grades how well the agent's reason explains a decision, against the
handler's reason, with the rubric and questions from our team's lab
(labs/week2day5.ipynb)."""

import logging
import os
from concurrent.futures import ThreadPoolExecutor
from functools import cache

from openrouter import OpenRouter
from openrouter.components import DecisionsResponse
from pydantic import BaseModel

from backend.settings import MOST_AT_ONCE

log = logging.getLogger(__name__)

JEV = "typesafe/jev-1.13"
OPENROUTER_URL = "https://openrouter.ai"
TIMEOUT_MS = 10_000

# Jev numbers the grades by their position in the list, so F is 0 and A is 3
RUBRIC = {
    "F": "different grounds from the handler's reason, or it contradicts the handler's"
    " reason",
    "C": "partly the same as the handler's reason: one of the handler's grounds or the"
    " section is missing, or it adds a ground the handler did not give",
    "B": "the same grounds and the same section of the policy wording as the handler's"
    " reason",
    "A": "the same grounds and section as the handler's reason, and clearly better"
    " expressed: clearer for the customer, with the section and the figures, shorter,"
    " and no jargon",
}
LETTERS = list(RUBRIC)

QUESTIONS = {
    "grade": {
        "type": "score",
        "instructions": "An expert claims handler decided a travel insurance claim and"
        " gave `handler.reason`, resting on `handler.reference`. Grade how well"
        " `agent.reason`, resting on `agent.section`, explains the same decision.",
        "criteria": [f"{letter}: {text}" for letter, text in RUBRIC.items()],
    },
    "same_grounds": {
        "type": "noul",
        "instructions": "`agent.reason` gives the same main grounds for the decision as"
        " `handler.reason`",
    },
    "same_section": {
        "type": "noul",
        "instructions": "`agent.section` or `agent.reason` refers to the same section"
        " of the policy wording as `handler.reference`",
    },
}


class HandlerReason(BaseModel):
    decision: str
    reason: str
    reference: str


class AgentReason(BaseModel):
    decision: str
    reason: str
    section: str


class Explanation(BaseModel):
    """What Jev sees: the handler's decision and reason beside the agent's, or no
    agent's when it decided nothing."""

    handler: HandlerReason
    agent: AgentReason | None


class Grade(BaseModel):
    """Jev's score from 0 to 3, its most likely letter, how likely the two checks are
    to be true, and what the call cost."""

    grade: float
    letter: str
    same_grounds: float
    same_section: float
    cost: float


class Score(BaseModel):
    score: float
    probabilities: dict[str, float]


class Check(BaseModel):
    noul: float


class Answers(BaseModel):
    """Jev's answers to the three questions."""

    grade: Score
    same_grounds: Check
    same_section: Check


UNDECIDED = Grade(grade=0, letter="F", same_grounds=0, same_section=0, cost=0)


@cache
def client() -> tuple[OpenRouter, str]:
    """Return the OpenRouter client and the address the judge is at."""
    key = os.getenv("OPENROUTER_API_KEY")
    return OpenRouter(api_key=key), os.getenv("OPENROUTER_URL", OPENROUTER_URL)


def ask(explanation: Explanation) -> DecisionsResponse:
    """Make the one call to Jev, with no retries."""
    openrouter, address = client()
    return openrouter.alpha.decisions.create(
        model=JEV,
        questions=QUESTIONS,
        state=explanation.model_dump(),
        server_url=address,
        timeout_ms=TIMEOUT_MS,
        retries=None,
    )


def grade(explanation: Explanation) -> Grade | None:
    """Grade an explanation: F for a claim the agent didn't decide, or none when Jev
    couldn't be asked."""
    if explanation.agent is None:
        return UNDECIDED
    try:
        response = ask(explanation)
        answers = Answers.model_validate(response.model_dump()["answers"])
        probabilities = answers.grade.probabilities
        most_likely = max(probabilities, key=lambda level: probabilities[level])
        return Grade(
            grade=answers.grade.score,
            letter=LETTERS[int(most_likely)],
            same_grounds=answers.same_grounds.noul,
            same_section=answers.same_section.noul,
            cost=response.usage.cost or 0.0,
        )
    except Exception:  # a judge that fails never stops an evaluation finishing
        log.warning("The judge couldn't grade a claim", exc_info=True)
        return None


def grade_all(explanations: dict[str, Explanation]) -> dict[str, Grade]:
    """Grade an evaluation's explanations at once, leaving out any that couldn't be
    graded. With MODEL_NAME set, the judge isn't asked and nothing is graded."""
    if os.getenv("MODEL_NAME") or not explanations:
        return {}
    with ThreadPoolExecutor(MOST_AT_ONCE) as pool:
        grades = zip(explanations, pool.map(grade, explanations.values()), strict=True)
        return {claim_id: given for claim_id, given in grades if given}
