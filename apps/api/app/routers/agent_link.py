"""The agent's page (ADR-059): public routes, reached by the agent's personal link only."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.schemas.crm_execution import (
    AgentLoadIn,
    AgentNoteIn,
    AgentPageOut,
    AgentPickDayOut,
    AgentVisitOut,
    MissingIn,
    PressIn,
    UsageIn,
)
from app.services import crm_agent_link as svc

router = APIRouter(prefix="/agent", tags=["agent"])
Db = Annotated[Session, Depends(get_db)]  # unscoped until the token names the company


def _private(response: Response) -> None:
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Robots-Tag"] = "noindex"


@router.get("/{token}")
def agent_page(token: str, response: Response, db: Db) -> AgentPageOut:
    _private(response)
    return svc.page(db, svc.agent_by_token(db, token))


@router.post("/{token}/visits/{visit_id}/arrive")
def arrive(
    token: str, visit_id: uuid.UUID, response: Response, db: Db, data: PressIn | None = None
) -> AgentVisitOut:
    _private(response)
    return svc.arrive(db, svc.agent_by_token(db, token), visit_id, data.at if data else None)


@router.post("/{token}/visits/{visit_id}/leave")
def leave(
    token: str, visit_id: uuid.UUID, response: Response, db: Db, data: PressIn | None = None
) -> AgentVisitOut:
    _private(response)
    return svc.leave(db, svc.agent_by_token(db, token), visit_id, data.at if data else None)


@router.put("/{token}/visits/{visit_id}/note")
def set_note(
    token: str, visit_id: uuid.UUID, data: AgentNoteIn, response: Response, db: Db
) -> AgentVisitOut:
    _private(response)
    return svc.set_note(db, svc.agent_by_token(db, token), visit_id, data.note)


@router.post("/{token}/visits/{visit_id}/usages", status_code=status.HTTP_201_CREATED)
def add_usage(
    token: str, visit_id: uuid.UUID, data: UsageIn, response: Response, db: Db
) -> AgentVisitOut:
    _private(response)
    return svc.add_usage(db, svc.agent_by_token(db, token), visit_id, data)


@router.delete("/{token}/visits/{visit_id}/usages/{usage_id}")
def remove_usage(
    token: str, visit_id: uuid.UUID, usage_id: uuid.UUID, response: Response, db: Db
) -> AgentVisitOut:
    _private(response)
    return svc.remove_usage(db, svc.agent_by_token(db, token), visit_id, usage_id)


@router.post("/{token}/picks")
def load(token: str, data: AgentLoadIn, response: Response, db: Db) -> list[AgentPickDayOut]:
    """« Chargé » on today's or tomorrow's list « à emporter »."""
    _private(response)
    return svc.load(db, svc.agent_by_token(db, token), data)


@router.post("/{token}/visits/{visit_id}/missing")
def report_missing(
    token: str, visit_id: uuid.UUID, data: MissingIn, response: Response, db: Db
) -> AgentVisitOut:
    _private(response)
    return svc.report_missing(db, svc.agent_by_token(db, token), visit_id, data)


@router.delete("/{token}/visits/{visit_id}/missing/{extra_id}")
def remove_missing(
    token: str, visit_id: uuid.UUID, extra_id: uuid.UUID, response: Response, db: Db
) -> AgentVisitOut:
    _private(response)
    return svc.remove_missing(db, svc.agent_by_token(db, token), visit_id, extra_id)
