"""CRM contracts: the list with its figures, a contract, and a contract made from a won dossier
or from an accepted quote (ADR-058)."""

import uuid

from fastapi import APIRouter, Depends, Response, status

from app.core.deps import PRICES, CurrentAuth, ScopedDb, require_module
from app.core.errors import ApiError
from app.db.models import Bid
from app.schemas.crm import (
    ContractIn,
    ContractOut,
    ContractsOut,
    ContractStatus,
    ContractStatusIn,
)
from app.schemas.crm_search import Search
from app.services import crm_contracts as svc
from app.services import crm_quotes

router = APIRouter(prefix="/crm", tags=["crm"], dependencies=[Depends(require_module("crm"))])


@router.get("/contracts")
def list_contracts(
    ctx: CurrentAuth,
    db: ScopedDb,
    status: ContractStatus | None = None,
    client_id: uuid.UUID | None = None,
    q: Search = None,
) -> ContractsOut:
    return svc.list_contracts(db, ctx.org.id, status=status, client_id=client_id, q=q)


@router.post("/contracts", status_code=status.HTTP_201_CREATED, dependencies=[PRICES])
def create_contract(data: ContractIn, ctx: CurrentAuth, db: ScopedDb) -> ContractOut:
    return svc.create_contract(db, ctx.user, data)


@router.get("/contracts/{contract_id}")
def get_contract(contract_id: uuid.UUID, _: CurrentAuth, db: ScopedDb) -> ContractOut:
    return svc.one_contract(db, contract_id)


@router.put("/contracts/{contract_id}", dependencies=[PRICES])
def update_contract(
    contract_id: uuid.UUID, data: ContractIn, ctx: CurrentAuth, db: ScopedDb
) -> ContractOut:
    return svc.update_contract(db, ctx.user, contract_id, data)


@router.put("/contracts/{contract_id}/status", dependencies=[PRICES])
def set_status(
    contract_id: uuid.UUID, data: ContractStatusIn, ctx: CurrentAuth, db: ScopedDb
) -> ContractOut:
    return svc.set_status(db, ctx.user, contract_id, data.status)


@router.delete(
    "/contracts/{contract_id}", status_code=status.HTTP_204_NO_CONTENT, dependencies=[PRICES]
)
def delete_contract(contract_id: uuid.UUID, ctx: CurrentAuth, db: ScopedDb) -> Response:
    svc.delete_contract(db, ctx.user, contract_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/bids/{bid_id}/contract",
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_module("reponse")), PRICES],
)
def contract_from_bid(
    bid_id: uuid.UUID, response: Response, ctx: CurrentAuth, db: ScopedDb
) -> ContractOut:
    """« Créer le contrat » on a won dossier: the same contract when it is already made."""
    bid = db.get(Bid, bid_id)
    if bid is None:
        raise ApiError(404, "not_found", "Dossier introuvable.")
    contract, made = svc.from_bid(db, ctx.user, bid)
    if not made:
        response.status_code = status.HTTP_200_OK
    return contract


@router.post(
    "/quotes/{quote_id}/contract", status_code=status.HTTP_201_CREATED, dependencies=[PRICES]
)
def contract_from_quote(
    quote_id: uuid.UUID, response: Response, ctx: CurrentAuth, db: ScopedDb
) -> ContractOut:
    """« Créer le contrat » on an accepted quote: the same contract when it is already made."""
    contract, made = svc.from_quote(db, ctx.user, crm_quotes.get_quote(db, quote_id))
    if not made:
        response.status_code = status.HTTP_200_OK
    return contract
