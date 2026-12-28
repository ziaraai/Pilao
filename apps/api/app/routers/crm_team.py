"""CRM team: the agents, their personal link, the products (ADR-059)."""

import uuid

from fastapi import APIRouter, Depends, Response, status

from app.core.deps import CurrentAuth, ScopedDb, require_module
from app.schemas.crm_execution import AgentIn, AgentLinkOut, AgentOut, ProductIn, ProductOut
from app.services import crm_team as svc

router = APIRouter(prefix="/crm", tags=["crm"], dependencies=[Depends(require_module("crm"))])


@router.get("/agents")
def list_agents(_: CurrentAuth, db: ScopedDb, archived: bool = False) -> list[AgentOut]:
    return svc.list_agents(db, archived)


@router.post("/agents", status_code=status.HTTP_201_CREATED)
def create_agent(data: AgentIn, ctx: CurrentAuth, db: ScopedDb) -> AgentOut:
    return svc.create_agent(db, ctx.user, data)


@router.put("/agents/{agent_id}")
def update_agent(agent_id: uuid.UUID, data: AgentIn, ctx: CurrentAuth, db: ScopedDb) -> AgentOut:
    return svc.update_agent(db, ctx.user, agent_id, data)


@router.delete("/agents/{agent_id}", status_code=status.HTTP_204_NO_CONTENT)
def archive_agent(agent_id: uuid.UUID, ctx: CurrentAuth, db: ScopedDb) -> Response:
    svc.remove_agent(db, ctx.user, agent_id, svc.today())
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/agents/{agent_id}/restore")
def restore_agent(agent_id: uuid.UUID, ctx: CurrentAuth, db: ScopedDb) -> AgentOut:
    return svc.restore_agent(db, ctx.user, agent_id)


@router.post("/agents/{agent_id}/link", status_code=status.HTTP_201_CREATED)
def new_link(agent_id: uuid.UUID, ctx: CurrentAuth, db: ScopedDb) -> AgentLinkOut:
    return svc.new_link(db, ctx.user, agent_id)


@router.delete("/agents/{agent_id}/link", status_code=status.HTTP_204_NO_CONTENT)
def cut_link(agent_id: uuid.UUID, ctx: CurrentAuth, db: ScopedDb) -> Response:
    svc.cut_link(db, ctx.user, agent_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/products")
def list_products(_: CurrentAuth, db: ScopedDb, archived: bool = False) -> list[ProductOut]:
    return svc.list_products(db, archived)


@router.post("/products", status_code=status.HTTP_201_CREATED)
def create_product(data: ProductIn, ctx: CurrentAuth, db: ScopedDb) -> ProductOut:
    return svc.create_product(db, ctx.user, data)


@router.put("/products/{product_id}")
def update_product(
    product_id: uuid.UUID, data: ProductIn, ctx: CurrentAuth, db: ScopedDb
) -> ProductOut:
    return svc.update_product(db, ctx.user, product_id, data)


@router.delete("/products/{product_id}", status_code=status.HTTP_204_NO_CONTENT)
def archive_product(product_id: uuid.UUID, ctx: CurrentAuth, db: ScopedDb) -> Response:
    svc.remove_product(db, ctx.user, product_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/products/{product_id}/restore")
def restore_product(product_id: uuid.UUID, ctx: CurrentAuth, db: ScopedDb) -> ProductOut:
    return svc.restore_product(db, ctx.user, product_id)
