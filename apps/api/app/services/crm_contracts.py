"""The maintenance contracts of the CRM (ADR-058): their number (the company's series, ADR-090),
their term, their notice; made by hand, from a won dossier or from an accepted quote."""

import uuid
from collections.abc import Sequence
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from app.core.errors import ApiError
from app.db.lookup import by_id
from app.db.models import (
    AuditLog,
    Bid,
    CrmClient,
    CrmContract,
    CrmInvoice,
    CrmSite,
    CrmVisit,
    Quote,
    User,
)
from app.domain.crm import contract_flags, matches, normalize_name, notice_deadline, term_end
from app.schemas.crm import (
    ContractIn,
    ContractOut,
    ContractsOut,
    ContractStatsOut,
    ContractStatus,
)
from app.services import credits, crm_invoices, crm_quotes, crm_visits, numbers, profile_sources
from app.services.crm_billing_settings import settings_row
from app.services.crm_clients import ensure_bid_client
from app.services.documents import PARIS

NOT_FOUND = "Contrat introuvable."
NOT_WON = "Le marché n'est pas encore gagné."
NOT_ACCEPTED = "Le devis n'est pas accepté."
NO_CLIENT = "Ce devis n'a pas de client : choisissez-le d'abord."
BID_SITE = "Lieu d'exécution"
USED = (
    "Ce contrat a déjà des passages faits ou une facture émise : arrêtez-le, il quitte les "
    "contrats actifs et son historique reste."
)


def _today() -> date:
    return datetime.now(UTC).astimezone(PARIS).date()


def get_contract(db: Session, contract_id: uuid.UUID) -> CrmContract:
    contract = db.get(CrmContract, contract_id)  # the session is scoped
    if contract is None:
        raise ApiError(404, "not_found", NOT_FOUND)
    return contract


VisitCounts = dict[uuid.UUID, tuple[int, int]]


def visit_counts(
    db: Session, first: date, last: date, contract_ids: list[uuid.UUID] | None = None
) -> VisitCounts:
    """Per contract, (done, planned) visits between two days; cancelled ones left out."""
    query = (
        select(
            CrmVisit.contract_id,
            func.sum(case((CrmVisit.status == "done", 1), else_=0)),
            func.count(),
        )
        .where(
            CrmVisit.contract_id.is_not(None),
            CrmVisit.status != "cancelled",
            CrmVisit.day >= first,
            CrmVisit.day <= last,
        )
        .group_by(CrmVisit.contract_id)
    )
    if contract_ids is not None:
        query = query.where(CrmVisit.contract_id.in_(contract_ids))
    return {k: (int(done or 0), int(total)) for k, done, total in db.execute(query) if k}


def _year(today: date) -> tuple[date, date]:
    return today.replace(month=1, day=1), today.replace(month=12, day=31)


def contracts_out(db: Session, contracts: Sequence[CrmContract], today: date) -> list[ContractOut]:
    """The contracts as the screens show them: their visits of the year, their clients and
    their sites read in one go."""
    year_visits = visit_counts(db, *_year(today), [k.id for k in contracts])
    clients = by_id(db, CrmClient, [k.client_id for k in contracts])
    sites = by_id(db, CrmSite, [k.site_id for k in contracts])
    return [
        _contract_out(
            k,
            today,
            clients[k.client_id],
            sites.get(k.site_id) if k.site_id else None,
            year_visits.get(k.id, (0, 0)),
        )
        for k in contracts
    ]


def _contract_out(
    contract: CrmContract,
    today: date,
    client: CrmClient,
    site: CrmSite | None,
    year_visits: tuple[int, int],
) -> ContractOut:
    done, planned = year_visits
    end = term_end(contract.ends_on, contract.tacit_renewal, today)
    deadline = notice_deadline(end, contract.notice_days)
    return ContractOut(
        id=contract.id,
        number=contract.number,
        proposed_number=contract.base_number,
        client_id=contract.client_id,
        client_name=client.name,
        site_id=contract.site_id,
        site_name=site.name if site else None,
        title=contract.title,
        frequency_count=contract.frequency_count,
        frequency_period=contract.frequency_period,
        frequency_note=contract.frequency_note,
        annual_price_cents=contract.annual_price_cents,
        billing=contract.billing,
        starts_on=contract.starts_on,
        ends_on=contract.ends_on,
        tacit_renewal=contract.tacit_renewal,
        notice_days=contract.notice_days,
        status=contract.status,
        notes=contract.notes,
        every_weeks=contract.every_weeks,
        holidays="keep" if contract.holidays == "keep" else "skip",
        billing_timing="start" if contract.billing_timing == "start" else "end",
        engagement_number=contract.engagement_number,
        service_code=contract.service_code,
        vat_bp=contract.vat_bp,
        term_end=end,
        notice_deadline=deadline,
        flags=contract_flags(contract.status, end, deadline, today),
        quote_id=contract.quote_id,
        bid_id=contract.bid_id,
        visits_year_done=done,
        visits_year_planned=planned,
    )


def one_contract(db: Session, contract_id: uuid.UUID) -> ContractOut:
    return contracts_out(db, [get_contract(db, contract_id)], _today())[0]


def list_contracts(
    db: Session,
    org_id: uuid.UUID,
    status: str | None = None,
    client_id: uuid.UUID | None = None,
    q: str | None = None,
) -> ContractsOut:
    """The contracts, newest first; the figures count the active ones (of the client asked),
    whatever the words searched."""
    query = (
        select(CrmContract)
        .where(CrmContract.org_id == org_id)
        .order_by(CrmContract.created_at.desc())
    )
    if client_id is not None:
        query = query.where(CrmContract.client_id == client_id)
    today = _today()
    contracts = list(db.scalars(query))
    ids = [k.id for k in contracts]
    items = contracts_out(db, contracts, today)
    active = [i for i in items if i.status == "active"]
    month_end = (today.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
    month = visit_counts(db, today.replace(day=1), month_end, ids).values()
    late = {i.contract_id for i, _ in crm_invoices.late_invoices(db, today) if i.contract_id}
    return ContractsOut(
        stats=ContractStatsOut(
            active_count=len(active),
            active_yearly_cents=sum(i.annual_price_cents for i in active),
            renewal_soon_count=sum(1 for i in active if "renewal_soon" in i.flags),
            visits_month_done=sum(done for done, _ in month),
            visits_month_planned=sum(planned for _, planned in month),
            late_count=len(late & set(ids)),
        ),
        items=[
            i
            for i in items
            if (status is None or i.status == status)
            and matches(q, [i.number, i.title, i.client_name, i.site_name])
        ],
    )


# ---------- writing ------------------------------------------------------------------------


def _audit(db: Session, user: User, action: str, contract: CrmContract) -> None:
    db.add(
        AuditLog(
            org_id=contract.org_id,
            user_id=user.id,
            action=action,
            entity="crm_contract",
            entity_id=contract.id,
            meta={"number": contract.number},
        )
    )


def _set_number(db: Session, contract: CrmContract, number: str | None) -> None:
    """The company's own number, never one another contract already has (its own or Pilao's,
    whatever the case); empty: back to the one its series gave."""
    if number is None:
        return
    if number == "" or number.casefold() == contract.base_number.casefold():
        contract.custom_number = None
        return
    wanted = number.casefold()
    query = select(CrmContract).where(
        CrmContract.org_id == contract.org_id, CrmContract.id != contract.id
    )
    for other in db.scalars(query):
        if wanted in (other.number.casefold(), other.base_number.casefold()):
            taken = other.number if other.number.casefold() == wanted else other.base_number
            raise ApiError(
                409,
                "number_taken",
                f"Le numéro {taken} est déjà celui du contrat « {other.title} ».",
            )
    contract.custom_number = number


def _new(db: Session, user: User, client: CrmClient, **fields: object) -> CrmContract:
    """A contract under the next number of the company's series (the caller holds the
    company's lock: two contracts at once never share a number)."""
    year = _today().year
    seq, number = numbers.upcoming(db, settings_row(db, client.org_id), "contract", year)
    contract = CrmContract(
        org_id=client.org_id,
        client_id=client.id,
        year=year,
        seq=seq,
        base_number=number,
        created_by=user.id,
        **fields,
    )
    db.add(contract)
    return contract


def _fields(data: ContractIn) -> dict[str, object]:
    return data.model_dump(exclude={"client_id", "site_id", "number"})


def create_contract(db: Session, user: User, data: ContractIn) -> ContractOut:
    credits.lock_org(db, user.org_id)
    client = crm_quotes.client_for(db, data.client_id)
    site_id = crm_quotes.site_for(db, client, data.site_id)
    contract = _new(db, user, client, site_id=site_id, **_fields(data))
    db.flush()
    _set_number(db, contract, data.number)
    _audit(db, user, "create", contract)
    db.commit()
    return one_contract(db, contract.id)


def _planned_by(contract: CrmContract) -> tuple[object, ...]:
    """What the visits made ahead depend on, besides the rhythm."""
    return (contract.status, contract.starts_on, contract.ends_on, contract.tacit_renewal)


def update_contract(
    db: Session, user: User, contract_id: uuid.UUID, data: ContractIn
) -> ContractOut:
    credits.lock_org(db, user.org_id)
    contract = get_contract(db, contract_id)
    watched = profile_sources.watch_references(db, work=contract)
    client = crm_quotes.client_for(db, data.client_id, keep=contract.client_id)
    contract.site_id = crm_quotes.site_for(db, client, data.site_id)
    contract.client_id = client.id
    before = _planned_by(contract)
    for key, value in _fields(data).items():
        setattr(contract, key, value)
    _set_number(db, contract, data.number)
    if _planned_by(contract) != before:  # paused, stopped, restarted, other dates (lot 2)
        crm_visits.replan(db, contract, _today())
    profile_sources.follow_references(db, watched)
    _audit(db, user, "update", contract)
    db.commit()
    return one_contract(db, contract.id)


def set_status(
    db: Session, user: User, contract_id: uuid.UUID, status: ContractStatus
) -> ContractOut:
    """« Mettre en pause », « Reprendre », « Arrêter », from the list: nothing else moves."""
    credits.lock_org(db, user.org_id)
    contract = get_contract(db, contract_id)
    if contract.status != status:
        watched = profile_sources.watch_references(db, work=contract)
        contract.status = status
        crm_visits.replan(db, contract, _today())
        profile_sources.follow_references(db, watched)
        _audit(db, user, "update", contract)
        db.commit()
    return one_contract(db, contract.id)


def delete_contract(db: Session, user: User, contract_id: uuid.UUID) -> None:
    """A contract made by mistake goes, with its planned visits and its draft invoices. Once
    someone worked there, or an invoice was issued, it is stopped instead."""
    credits.lock_org(db, user.org_id)
    contract = get_contract(db, contract_id)
    invoices = db.scalars(select(CrmInvoice).where(CrmInvoice.contract_id == contract.id)).all()
    if any(i.status != "draft" for i in invoices) or crm_visits.has_worked(db, contract):
        raise ApiError(409, "contract_used", USED)
    for invoice in invoices:
        crm_invoices.audit(db, user, "delete", invoice)
        db.delete(invoice)
    _audit(db, user, "delete", contract)
    db.delete(contract)
    db.commit()


def _bid_site(db: Session, client: CrmClient, address: str | None) -> uuid.UUID | None:
    """The place of the contract: the client's site at the same address, else a new one."""
    if not address or not address.strip():
        return None
    wanted = normalize_name(address)
    for site in db.scalars(select(CrmSite).where(CrmSite.client_id == client.id)):
        if site.address_line and normalize_name(site.address_line) == wanted:
            return site.id
    site = CrmSite(
        org_id=client.org_id, client_id=client.id, name=BID_SITE, address_line=address.strip()
    )
    db.add(site)
    db.flush()
    return site.id


def from_bid(db: Session, user: User, bid: Bid) -> tuple[ContractOut, bool]:
    """The contract of a won dossier: (the contract, made now). Called again, the same one."""
    credits.lock_org(db, bid.org_id)  # a double click makes one contract
    existing = db.scalar(select(CrmContract).where(CrmContract.bid_id == bid.id).limit(1))
    if existing is not None:
        return one_contract(db, existing.id), False
    if bid.status != "won":
        raise ApiError(409, "not_won", NOT_WON)
    client = ensure_bid_client(db, bid)
    contract = _new(
        db,
        user,
        client,
        site_id=_bid_site(db, client, bid.site_address),
        title=bid.title,
        annual_price_cents=bid.submitted_amount_cents or 0,
        billing="monthly",
        starts_on=_today(),
        tacit_renewal=False,  # a public contract is renewed only by its own terms
        bid_id=bid.id,
        notes=f"Marché {bid.reference}" if bid.reference else None,
    )
    db.flush()
    _audit(db, user, "create", contract)
    db.commit()
    return one_contract(db, contract.id), True


def from_quote(db: Session, user: User, quote: Quote) -> tuple[ContractOut, bool]:
    """The contract of an accepted quote: its client, site, object and amount a year (to be
    corrected when the quote was a month's)."""
    credits.lock_org(db, quote.org_id)
    existing = db.scalar(select(CrmContract).where(CrmContract.quote_id == quote.id).limit(1))
    if existing is not None:
        return one_contract(db, existing.id), False
    if quote.stage != "accepted":
        raise ApiError(409, "not_accepted", NOT_ACCEPTED)
    bid = db.get(Bid, quote.bid_id) if quote.bid_id else None
    if quote.client_id is None and bid is not None:
        quote.client_id = ensure_bid_client(db, bid).id
    client = db.get(CrmClient, quote.client_id) if quote.client_id else None
    if client is None:
        raise ApiError(409, "no_client", NO_CLIENT)
    contract = _new(
        db,
        user,
        client,
        site_id=quote.site_id,
        title=quote.title or (bid.title if bid else "Contrat d'entretien"),
        annual_price_cents=crm_quotes.quote_total(db, quote) or 0,
        billing="monthly",
        starts_on=_today(),
        tacit_renewal=True,
        quote_id=quote.id,
        bid_id=quote.bid_id,
    )
    db.flush()
    _audit(db, user, "create", contract)
    db.commit()
    return one_contract(db, contract.id), True
