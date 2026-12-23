"""The dossiers already analysed take the postponement read in their DCE (ADR-075)

Data only. Until now a later date read in the DCE only gave a warning, and the dossier kept the
date of the notice. The former date stays one click away in the dossier.

Revision ID: 0052
Revises: 0051
Create Date: 2026-12-23 17:30:00.000000

"""

import json
from collections.abc import Sequence
from datetime import UTC, date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0052"
down_revision: str | Sequence[str] | None = "0051"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

PARIS = ZoneInfo("Europe/Paris")
OLD_WARNING = "La date limite du DCE ("  # the dossier says it better now


def _moment(value: Any) -> datetime | None:
    """As ``app.domain.deadlines.parse_datetime`` on this day."""
    if not isinstance(value, str) or not value.strip():
        return None
    text = value.strip()
    try:
        if len(text) == 10:
            parsed = datetime.combine(date.fromisoformat(text), time(23, 59))
        else:
            parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=PARIS)


def apply_postponements(conn: sa.Connection) -> None:
    rows = conn.execute(
        sa.text(
            "select distinct on (b.id) b.id, b.deadline_at, b.status, b.facts_sources,"
            " b.dce_watch, a.id as analysis_id, a.warnings,"
            " a.data #> '{key_info,submission_deadline}' as read"
            " from bids b join dce_analyses a on a.bid_id = b.id"
            " where a.status = 'ready' and b.kind = 'tender'"
            " order by b.id, a.created_at desc"
        )
    ).all()
    for row in rows:
        warnings = [w for w in row.warnings or [] if not str(w).startswith(OLD_WARNING)]
        if warnings != (row.warnings or []):
            conn.execute(
                sa.text("update dce_analyses set warnings = cast(:w as jsonb) where id = :id"),
                {"w": json.dumps(warnings), "id": row.analysis_id},
            )
        found = row.read if isinstance(row.read, dict) else {}
        read, current = _moment(found.get("value")), row.deadline_at
        shown = _moment((row.dce_watch or {}).get("deadline_at"))
        if (
            row.status not in ("to_review", "in_progress")
            or read is None
            or current is None
            or not timedelta(minutes=1) < read - current <= timedelta(days=365)
            or (shown is not None and abs(shown - current) <= timedelta(minutes=1))
        ):
            continue  # the platform shows this very date: the dossier will only propose
        mark = {
            "by": "dce",
            "at": datetime.now(UTC).isoformat(),
            "former": current.isoformat(),
            "source": found.get("source"),
        }
        conn.execute(
            sa.text(
                "update bids set deadline_at = :d, facts_sources = cast(:s as jsonb) where id = :id"
            ),
            {
                "d": read,
                "s": json.dumps({**(row.facts_sources or {}), "deadline_at": mark}),
                "id": row.id,
            },
        )


def upgrade() -> None:
    apply_postponements(op.get_bind())


def downgrade() -> None:
    pass  # the former date is in ``facts_sources``: nothing to undo in the schema
