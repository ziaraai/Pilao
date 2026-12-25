"""Rows read in one question (ADR-089): what a list leans on, instead of one question a line."""

import uuid
from collections.abc import Iterable

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.base import IdMixin


def by_id[Row: IdMixin](
    db: Session, model: type[Row], ids: Iterable[uuid.UUID | None]
) -> dict[uuid.UUID, Row]:
    """The rows asked for, by their id (the empty ids left out). The session is scoped: another
    company's row is not there."""
    wanted = {i for i in ids if i is not None}
    if not wanted:
        return {}
    return {row.id: row for row in db.scalars(select(model).where(model.id.in_(wanted)))}
