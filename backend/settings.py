"""The business's settings: the approval limit and the numbers the improver works to.

Every change is kept as a new record of them all, with who made it and when, and the
newest is in force. The models allowed are set in data/improvement.json only.
"""

import json
import os
from itertools import pairwise
from typing import Annotated, Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import Connection, RowMapping, insert, select

from backend import db
from backend.auth import Handler, senior_to
from backend.db import Conn, Reader
from backend.records import load

MOST_AT_ONCE = 25

Share = Annotated[float, Field(ge=0, le=1)]
Grade = Annotated[float, Field(ge=0, le=3)]
Times = Annotated[float, Field(ge=0, le=10)]

router = APIRouter()


class Objectives(BaseModel):
    """The floors a version must meet on the held-out set."""

    accuracy: Share
    grade: Grade


class Margins(Objectives):
    """How far each measure may move. Accuracy and the grade are differences; cost
    and time per claim are fractions of the old value."""

    cost_per_claim: Times
    seconds_per_claim: Times


class Settings(BaseModel):
    approval_limit: float = Field(ge=0, le=100_000)
    objectives: Objectives
    noise: Margins
    tolerance: Margins
    spending_limit: float = Field(gt=0, le=100)
    agents_at_once: int = Field(ge=1, le=MOST_AT_ONCE)


class ModelAllowed(BaseModel):
    """A model the claim agent may use, with its prices in dollars per million
    tokens."""

    model: str
    reasoning_efforts: list[str]
    input_price: float
    output_price: float


class SettingChange(BaseModel):
    setting: str
    old: float
    new: float
    changed_by: str
    changed_at: str


class SettingsInForce(BaseModel):
    settings: Settings
    changes: list[SettingChange]
    models_allowed: list[ModelAllowed]


def first_settings() -> Settings:
    """The settings the business starts with, from data/."""
    limit = load("company.json")["payout_approval_limit"]
    return Settings(approval_limit=limit, **load("improvement.json"))


def current_settings(conn: Connection) -> Settings:
    """Return the settings in force."""
    record = conn.execute(
        select(db.setting_changes.c.record)
        .order_by(db.setting_changes.c.change_id.desc())
        .limit(1)
    ).scalar_one()
    return Settings.model_validate_json(record)


def models_allowed() -> list[ModelAllowed]:
    """The models the claim agent may use: those in data/improvement.json, or only
    the one in MODEL_NAME, at no price."""
    only = os.getenv("MODEL_NAME")
    if only:
        return [
            ModelAllowed(
                model=only,
                reasoning_efforts=["default"],
                input_price=0,
                output_price=0,
            )
        ]
    return [ModelAllowed(**m) for m in load("improvement.json")["models_allowed"]]


def record_settings(
    conn: Connection, settings: Settings, handler_id: str | None
) -> None:
    """Put new settings in force, with the handler who changed them."""
    conn.execute(
        insert(db.setting_changes).values(
            handler_id=handler_id, at=db.now(), record=settings.model_dump_json()
        )
    )


def named(record: dict[str, Any]) -> dict[str, float]:
    """Give each number in a record of the settings a name, such as noise.grade."""
    names: dict[str, float] = {}
    for name, value in record.items():
        if isinstance(value, dict):
            names.update({f"{name}.{measure}": v for measure, v in value.items()})
        else:
            names[name] = value
    return names


def changes_between(old: RowMapping, new: RowMapping) -> list[SettingChange]:
    """Return each setting that differs between a record and the one after it."""
    before, after = (named(json.loads(row["record"])) for row in (old, new))
    return [
        SettingChange(
            setting=name,
            old=before[name],
            new=value,
            changed_by=new["name"],
            changed_at=new["at"],
        )
        for name, value in after.items()
        if value != before[name]
    ]


@router.get("/api/settings", operation_id="get_settings")
def get_settings(conn: Reader) -> SettingsInForce:
    """Get the settings in force, every change to them, and the models allowed."""
    rows = (
        conn.execute(
            select(
                db.setting_changes.c.record,
                db.setting_changes.c.at,
                db.handlers.c.name,
            )
            .select_from(db.setting_changes.outerjoin(db.handlers))
            .order_by(db.setting_changes.c.change_id)
        )
        .mappings()
        .all()
    )
    changes = [c for old, new in pairwise(rows) for c in changes_between(old, new)]
    return SettingsInForce(
        settings=Settings.model_validate_json(rows[-1]["record"]),
        changes=changes[::-1],
        models_allowed=models_allowed(),
    )


@router.post("/api/settings", operation_id="change_settings")
def change_settings(
    settings: Settings,
    handler: Annotated[Handler, Depends(senior_to("change the settings"))],
    conn: Conn,
) -> Settings:
    """Change the settings as the signed-in handler."""
    record_settings(conn, settings, handler.handler_id)
    return settings
