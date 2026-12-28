"""The team of the CRM (ADR-059): the agents, their personal link, and the products they use.

The link is shown once: only the hash of its token is kept, a lost link is replaced."""

import uuid
from collections.abc import Sequence
from datetime import UTC, date, datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import ApiError
from app.core.security import hash_token, new_token
from app.db.models import AuditLog, CrmAgent, CrmProduct, CrmSlot, CrmVisit, CrmVisitAgent, User
from app.schemas.crm_execution import AgentIn, AgentLinkOut, AgentOut, ProductIn, ProductOut
from app.services import crm_stock, profile_sources
from app.services.documents import PARIS
from app.services.profile import ensure_files_belong_to_org

MAX_AGENTS = 500
MAX_PRODUCTS = 500
AGENT_NOT_FOUND = "Agent introuvable."
AGENT_AMOUNTS = ("hourly_cost_cents",)
PRODUCT_AMOUNTS = ("cost_cents", "price_cents")


def _now() -> datetime:
    return datetime.now(UTC)


def today() -> date:
    """Today in Paris."""
    return _now().astimezone(PARIS).date()


def _audit(db: Session, user: User, action: str, entity: str, row: CrmAgent | CrmProduct) -> None:
    db.add(
        AuditLog(
            org_id=row.org_id,
            user_id=user.id,
            action=action,
            entity=entity,
            entity_id=row.id,
            meta={"name": row.name},
        )
    )


def agent_url(token: str) -> str:
    return f"{get_settings().app_base_url}/a/{token}"


# ---------- agents -------------------------------------------------------------------------


def agent_out(agent: CrmAgent) -> AgentOut:
    return AgentOut(
        id=agent.id,
        name=agent.name,
        phone=agent.phone,
        qualification=agent.qualification,
        contract_type=agent.contract_type,
        hourly_cost_cents=agent.hourly_cost_cents,
        archived=agent.archived_at is not None,
        has_link=agent.link_token_hash is not None,
        link_created_at=agent.link_created_at,
    )


def get_agent(db: Session, agent_id: uuid.UUID) -> CrmAgent:
    agent = db.get(CrmAgent, agent_id)  # the session is scoped
    if agent is None:
        raise ApiError(404, "not_found", AGENT_NOT_FOUND)
    return agent


def list_agents(db: Session, archived: bool = False) -> list[AgentOut]:
    query = select(CrmAgent).order_by(func.lower(CrmAgent.name), CrmAgent.created_at)
    if archived:
        query = query.where(CrmAgent.archived_at.is_not(None))
    else:
        query = query.where(CrmAgent.archived_at.is_(None))
    return [agent_out(a) for a in db.scalars(query)]


def _seen(user: User, values: dict[str, Any], amounts: Sequence[str]) -> dict[str, Any]:
    """What this account may write: without the prices, an amount is left as it is (ADR-066)."""
    if user.can_see_prices:
        return values
    return {key: value for key, value in values.items() if key not in amounts}


def _room_for_an_agent(db: Session) -> None:
    count = db.scalar(select(func.count(CrmAgent.id)).where(CrmAgent.archived_at.is_(None))) or 0
    if count >= MAX_AGENTS:
        raise ApiError(422, "team_full", f"{MAX_AGENTS} agents au plus.")


def create_agent(db: Session, user: User, data: AgentIn) -> AgentOut:
    _room_for_an_agent(db)
    agent = CrmAgent(org_id=user.org_id, **_seen(user, data.model_dump(), AGENT_AMOUNTS))
    db.add(agent)
    db.flush()
    _audit(db, user, "create", "crm_agent", agent)
    profile_sources.sync_team(db)
    db.commit()
    return agent_out(agent)


def update_agent(db: Session, user: User, agent_id: uuid.UUID, data: AgentIn) -> AgentOut:
    agent = get_agent(db, agent_id)
    for key, value in _seen(user, data.model_dump(), AGENT_AMOUNTS).items():
        setattr(agent, key, value)
    _audit(db, user, "update", "crm_agent", agent)
    profile_sources.sync_team(db)
    db.commit()
    return agent_out(agent)


def archive_agent(db: Session, agent: CrmAgent, today: date) -> None:
    """Cut the link, take the agent off the contracts' rhythm and off the visits to come that
    nobody clocked; the past and the clocked visits keep the agent (their hours are real)."""
    agent.archived_at = agent.archived_at or _now()
    agent.link_token_hash = None
    agent.link_created_at = None
    for slot in db.scalars(select(CrmSlot).where(CrmSlot.agent_ids.contains([agent.id]))):
        slot.agent_ids = [a for a in slot.agent_ids if a != agent.id]
    future = db.scalars(
        select(CrmVisitAgent)
        .join(CrmVisit, CrmVisit.id == CrmVisitAgent.visit_id)
        .where(
            CrmVisitAgent.agent_id == agent.id,
            CrmVisitAgent.arrived_at.is_(None),
            CrmVisit.day >= today,
            CrmVisit.status == "planned",
        )
    )
    for row in future:
        db.delete(row)


def remove_agent(db: Session, user: User, agent_id: uuid.UUID, today: date) -> None:
    agent = get_agent(db, agent_id)
    archive_agent(db, agent, today)
    _audit(db, user, "archive", "crm_agent", agent)
    profile_sources.sync_team(db)
    db.commit()


def restore_agent(db: Session, user: User, agent_id: uuid.UUID) -> AgentOut:
    """Back in the team; without a link nor visits: they were taken away with the archive."""
    agent = get_agent(db, agent_id)
    if agent.archived_at is not None:
        _room_for_an_agent(db)
        agent.archived_at = None
        _audit(db, user, "restore", "crm_agent", agent)
        profile_sources.sync_team(db)
        db.commit()
    return agent_out(agent)


def new_link(db: Session, user: User, agent_id: uuid.UUID) -> AgentLinkOut:
    """A new personal link: the previous one stops working."""
    agent = get_agent(db, agent_id)
    if agent.archived_at is not None:
        raise ApiError(409, "agent_archived", "Cet agent est archivé : il n'a plus de lien.")
    token = new_token()
    agent.link_token_hash = hash_token(token)
    agent.link_created_at = _now()
    _audit(db, user, "link", "crm_agent", agent)
    db.commit()
    return AgentLinkOut(url=agent_url(token), phone=agent.phone)


def cut_link(db: Session, user: User, agent_id: uuid.UUID) -> None:
    agent = get_agent(db, agent_id)
    agent.link_token_hash = None
    agent.link_created_at = None
    _audit(db, user, "unlink", "crm_agent", agent)
    db.commit()


# ---------- products -----------------------------------------------------------------------


def get_product(db: Session, product_id: uuid.UUID) -> CrmProduct:
    return crm_stock.get_product(db, product_id)


def list_products(db: Session, archived: bool = False) -> list[ProductOut]:
    query = select(CrmProduct).order_by(func.lower(CrmProduct.name), CrmProduct.created_at)
    if archived:
        query = query.where(CrmProduct.archived_at.is_not(None))
    else:
        query = query.where(CrmProduct.archived_at.is_(None))
    products = list(db.scalars(query))
    names = crm_stock.supplier_names(db, products)
    return [
        crm_stock.product_out(p, names.get(p.supplier_id) if p.supplier_id else None)
        for p in products
    ]


def _room_for_a_product(db: Session) -> None:
    count = (
        db.scalar(select(func.count(CrmProduct.id)).where(CrmProduct.archived_at.is_(None))) or 0
    )
    if count >= MAX_PRODUCTS:
        raise ApiError(422, "products_full", f"{MAX_PRODUCTS} produits au plus.")


def create_product(db: Session, user: User, data: ProductIn) -> ProductOut:
    _room_for_a_product(db)
    crm_stock.check_supplier(db, data.supplier_id)
    ensure_files_belong_to_org(db, data.sheet_file_id)
    values = _seen(user, data.model_dump(exclude={"stock_qty"}), PRODUCT_AMOUNTS)
    product = CrmProduct(org_id=user.org_id, **values)
    db.add(product)
    db.flush()
    if data.stock_qty:  # the first count (lot 4): a move, like every change of the stock
        crm_stock.move(db, product, "count", data.stock_qty, user_id=user.id)
    _audit(db, user, "create", "crm_product", product)
    db.commit()
    return crm_stock.one_product_out(db, product)


def update_product(db: Session, user: User, product_id: uuid.UUID, data: ProductIn) -> ProductOut:
    """Never the stock: it changes by a count, a correction or a move."""
    product = get_product(db, product_id)
    if data.supplier_id != product.supplier_id:
        crm_stock.check_supplier(db, data.supplier_id)
    ensure_files_belong_to_org(db, data.sheet_file_id)
    values = _seen(user, data.model_dump(exclude={"stock_qty"}), PRODUCT_AMOUNTS)
    for key, value in values.items():
        setattr(product, key, value)
    profile_sources.sync_product(db, product)
    _audit(db, user, "update", "crm_product", product)
    db.commit()
    return crm_stock.one_product_out(db, product)


def remove_product(db: Session, user: User, product_id: uuid.UUID) -> None:
    """Archived, never deleted: the quantities already noted keep their product."""
    product = get_product(db, product_id)
    product.archived_at = product.archived_at or _now()
    profile_sources.sync_product(db, product)
    _audit(db, user, "archive", "crm_product", product)
    db.commit()


def restore_product(db: Session, user: User, product_id: uuid.UUID) -> ProductOut:
    product = get_product(db, product_id)
    if product.archived_at is not None:
        _room_for_a_product(db)
        product.archived_at = None  # its line of the profile is proposed again, not written
        _audit(db, user, "restore", "crm_product", product)
        db.commit()
    return crm_stock.one_product_out(db, product)
