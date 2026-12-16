"""The claim agent's configuration in versions: its instructions, model and reasoning
effort. One version is current, and every dispatch uses it. The improver's recipe is
kept in versions too."""

import os
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from sqlalchemy import Connection, RowMapping, insert, select

from backend import db
from backend.db import Reader
from backend.diffs import DiffLine, diff

INSTRUCTIONS = Path(__file__).parent / "instructions"
FIRST_MODEL = "openai/gpt-6-luna"
FIRST_EFFORT = "low"
SEEDING = "Original setup"

State = Literal["current", "kept", "rolled_back", "under_test"]

router = APIRouter()


class Configuration(BaseModel):
    """What the claim agent is built from."""

    version: int
    instructions: str
    model: str
    reasoning_effort: str


class Version(Configuration):
    """One version, with why it was made, by whom, and where it stands."""

    based_on: int | None
    reason: str
    proposed_by: str
    approved_by: str | None
    created_at: str
    round_id: int | None
    state: State


class VersionDetail(BaseModel):
    """A version beside the one it was changed from."""

    version: Version
    before: Version | None
    changes: list[DiffLine]


class Recipe(BaseModel):
    """One version of the improver's recipe, with what it changed."""

    version: int
    recipe: str
    reason: str
    proposed_by: str
    approved_by: str | None
    created_at: str
    round_id: int | None
    changes: list[DiffLine]


VERSION_QUERY = select(
    db.configurations, db.handlers.c.name.label("approved_by")
).select_from(
    db.configurations.outerjoin(
        db.handlers, db.handlers.c.handler_id == db.configurations.c.approver_id
    )
)


def as_version(row: RowMapping) -> Version:
    """Read a version's row. With MODEL_NAME set, every version uses its model."""
    only = os.getenv("MODEL_NAME")
    if only:
        return Version(**{**row, "model": only, "reasoning_effort": "default"})
    return Version(**row)


def find_version(conn: Connection, version: int) -> Version:
    """Return one version, or raise 404."""
    row = (
        conn.execute(VERSION_QUERY.where(db.configurations.c.version == version))
        .mappings()
        .first()
    )
    if row is None:
        raise HTTPException(404, f"No version {version}")
    return as_version(row)


def current_version(conn: Connection) -> Version:
    """Return the version every dispatch uses."""
    rows = conn.execute(VERSION_QUERY.where(db.configurations.c.state == "current"))
    return as_version(rows.mappings().one())


def store_first_versions(conn: Connection) -> None:
    """Seed version 1 of the configuration and of the improver's recipe."""
    conn.execute(
        insert(db.configurations).values(
            version=1,
            instructions=(INSTRUCTIONS / "claim.md").read_text(encoding="utf-8"),
            model=FIRST_MODEL,
            reasoning_effort=FIRST_EFFORT,
            reason="The claim agent as it was before the improver.",
            proposed_by=SEEDING,
            created_at=db.now(),
            state="current",
        )
    )
    conn.execute(
        insert(db.recipes).values(
            version=1,
            recipe=(INSTRUCTIONS / "recipe.md").read_text(encoding="utf-8"),
            reason="The first recipe: a rule for each mistake.",
            proposed_by=SEEDING,
            created_at=db.now(),
        )
    )


@router.get("/api/configurations/{version}", operation_id="get_version")
def get_version(version: int, conn: Reader) -> VersionDetail:
    """Get one version of the claim agent's configuration, with what it changed."""
    found = find_version(conn, version)
    before = None if found.based_on is None else find_version(conn, found.based_on)
    changes = diff(before.instructions, found.instructions) if before else []
    return VersionDetail(version=found, before=before, changes=changes)


@router.get(
    "/api/configurations/{version}/agent", operation_id="get_agent_configuration"
)
def get_agent_configuration(
    version: int | Literal["current"], conn: Reader
) -> Configuration:
    """Get what the claim agent is built from in one version, or the current one."""
    found = (
        current_version(conn) if version == "current" else find_version(conn, version)
    )
    return Configuration(**found.model_dump(include=set(Configuration.model_fields)))


@router.get("/api/recipes", operation_id="list_recipes")
def list_recipes(conn: Reader) -> list[Recipe]:
    """List the versions of the improver's recipe, newest first, with each change."""
    rows = (
        conn.execute(
            select(db.recipes, db.handlers.c.name.label("approved_by"))
            .select_from(db.recipes.outerjoin(db.handlers))
            .order_by(db.recipes.c.version)
        )
        .mappings()
        .all()
    )
    befores = ["", *(row["recipe"] for row in rows)]
    recipes = [
        Recipe(**row, changes=diff(before, row["recipe"]) if before else [])
        for before, row in zip(befores, rows, strict=False)
    ]
    return recipes[::-1]
