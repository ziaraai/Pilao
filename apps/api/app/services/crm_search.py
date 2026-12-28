"""One search over the company's records (ADR-066): a name or a number, whatever it belongs to.

What the assistant and the CRM's search bar ask first: « le contrat Dupont », « la commande de
gants ». A line says what it is and where to open it, never an amount."""

import uuid
from collections.abc import Iterator
from urllib.parse import quote as url_quote

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import (
    Bid,
    CrmAgent,
    CrmClient,
    CrmContract,
    CrmInvoice,
    CrmOrder,
    CrmOrderLine,
    CrmProduct,
    CrmProject,
    CrmSite,
    CrmSupplier,
    Organization,
    Quote,
    User,
)
from app.domain.crm import matches, normalize_name
from app.modules import has_module
from app.schemas.crm_search import SearchItemOut, SearchKind, SearchOut
from app.services.crm_clients import BID_NAMES, CONTRACT_NAMES, STAGE_NAMES, contact_names

CLIENT_KINDS = {"company": "Entreprise", "public": "Client public", "individual": "Particulier"}
PROJECT_NAMES = {
    "planned": "prévu",
    "in_progress": "en cours",
    "done": "terminé",
    "cancelled": "annulé",
}
INVOICE_NAMES = {"draft": "brouillon", "cancelled": "annulée"}
ORDER_NAMES = {
    "draft": "brouillon",
    "ordered": "commandée",
    "partial": "reçue en partie",
    "received": "reçue",
    "cancelled": "annulée",
}


def _line(*parts: str | None) -> str:
    return " · ".join(p for p in parts if p)


def _item(kind: SearchKind, row_id: uuid.UUID, title: str, detail: str, href: str) -> SearchItemOut:
    return SearchItemOut(kind=kind, id=row_id, title=title, detail=detail, href=href)


def _clients(db: Session, q: str) -> Iterator[SearchItemOut]:
    contacts = contact_names(db)
    rows = db.scalars(select(CrmClient).where(CrmClient.archived_at.is_(None))).all()
    for c in sorted(rows, key=lambda c: normalize_name(c.name)):
        if matches(q, [c.name, c.city, c.siret, *contacts.get(c.id, [])]):
            detail = _line(CLIENT_KINDS.get(c.kind, "Client"), c.city)
            yield _item("client", c.id, c.name, detail, f"/crm/clients/{c.id}")


def _contracts(db: Session, q: str, names: dict[uuid.UUID, str]) -> Iterator[SearchItemOut]:
    sites = {s.id: s.name for s in db.scalars(select(CrmSite))}
    for k in db.scalars(select(CrmContract).order_by(CrmContract.created_at.desc())):
        client = names.get(k.client_id)
        if matches(q, [k.number, k.title, client, sites.get(k.site_id) if k.site_id else None]):
            status = CONTRACT_NAMES.get(k.status, k.status)
            detail = _line(f"Contrat {k.number}", status, client)
            yield _item("contract", k.id, k.title, detail, f"/crm/contrats/{k.id}")


def _projects(db: Session, q: str, names: dict[uuid.UUID, str]) -> Iterator[SearchItemOut]:
    sites = {s.id: s.name for s in db.scalars(select(CrmSite))}
    for p in db.scalars(select(CrmProject).order_by(CrmProject.created_at.desc())):
        client = names.get(p.client_id)
        if matches(q, [p.title, client, sites.get(p.site_id) if p.site_id else None]):
            detail = _line("Chantier", PROJECT_NAMES.get(p.status, p.status), client)
            yield _item("project", p.id, p.title, detail, f"/crm/chantiers/{p.id}")


def _quotes(db: Session, q: str, names: dict[uuid.UUID, str]) -> Iterator[SearchItemOut]:
    bids = {b.id: b for b in db.scalars(select(Bid))}
    for row in db.scalars(select(Quote).order_by(Quote.created_at.desc())):
        bid = bids.get(row.bid_id) if row.bid_id else None
        client = names.get(row.client_id) if row.client_id else (bid.buyer_name if bid else None)
        title = row.title or (bid.title if bid else None) or f"Devis {row.number}"
        if matches(q, [row.number, title, client]):
            detail = _line(f"Devis {row.number}", STAGE_NAMES.get(row.stage, row.stage), client)
            yield _item("quote", row.id, title, detail, f"/crm/devis/{row.id}")


def _invoices(db: Session, q: str, names: dict[uuid.UUID, str]) -> Iterator[SearchItemOut]:
    for i in db.scalars(select(CrmInvoice).order_by(CrmInvoice.created_at.desc())):
        client = names.get(i.client_id)
        if matches(q, [i.number, i.title, client]):
            word = "Avoir" if i.kind == "credit" else "Facture"
            detail = _line(f"{word} {i.number or ''}".strip(), INVOICE_NAMES.get(i.status), client)
            yield _item("invoice", i.id, i.title, detail, f"/crm/factures/{i.id}")


def _orders(db: Session, q: str) -> Iterator[SearchItemOut]:
    suppliers = {s.id: s.name for s in db.scalars(select(CrmSupplier))}
    works = {p.id: p.title for p in db.scalars(select(CrmProject))}
    labels: dict[uuid.UUID, list[str]] = {}
    for line in db.scalars(select(CrmOrderLine).order_by(CrmOrderLine.position)):
        labels.setdefault(line.order_id, []).append(line.label)
    for o in db.scalars(select(CrmOrder).order_by(CrmOrder.created_at.desc())):
        supplier, mine = suppliers.get(o.supplier_id), labels.get(o.id, [])
        work = works.get(o.project_id) if o.project_id else None
        if matches(q, [o.number, supplier, work, *mine]):
            title = _line(f"Commande {o.number or ''}".strip(), supplier)
            shown = ", ".join(mine[:2]) + ("…" if len(mine) > 2 else "")
            detail = _line(ORDER_NAMES.get(o.status, o.status), shown)
            yield _item("order", o.id, title, detail, f"/crm/commandes/{o.id}")


def _bids(db: Session, q: str) -> Iterator[SearchItemOut]:
    for b in db.scalars(select(Bid).order_by(Bid.created_at.desc())):
        if matches(q, [b.title, b.buyer_name, b.reference]):
            word = "Consultation" if b.kind == "consultation" else "Appel d'offres"
            state = "archivé" if b.archived_at else BID_NAMES.get(b.status, b.status)
            detail = _line(word, state, b.buyer_name)
            yield _item("bid", b.id, b.title, detail, f"/dossiers/{b.id}")


def _agents(db: Session, q: str) -> Iterator[SearchItemOut]:
    query = select(CrmAgent).where(CrmAgent.archived_at.is_(None)).order_by(CrmAgent.name)
    for a in db.scalars(query):
        if matches(q, [a.name, a.qualification]):
            yield _item("agent", a.id, a.name, _line("Agent", a.qualification), "/crm/equipe")


def _products(db: Session, q: str) -> Iterator[SearchItemOut]:
    query = select(CrmProduct).where(CrmProduct.archived_at.is_(None)).order_by(CrmProduct.name)
    for p in db.scalars(query):
        if matches(q, [p.name, p.supplier_ref]):
            href = f"/crm/stock?q={url_quote(p.name)}"
            yield _item("product", p.id, p.name, _line("Article", p.storage), href)


def _suppliers(db: Session, q: str) -> Iterator[SearchItemOut]:
    rows = db.scalars(select(CrmSupplier).where(CrmSupplier.archived_at.is_(None))).all()
    for s in sorted(rows, key=lambda s: normalize_name(s.name)):
        if matches(q, [s.name, s.contact_name]):
            href = f"/crm/commandes?onglet=fournisseurs&fournisseur={s.id}"
            yield _item("supplier", s.id, s.name, _line("Fournisseur", s.contact_name), href)


def by_kind(db: Session, kind: SearchKind, q: str) -> Iterator[SearchItemOut]:
    """The records of one kind holding every word of ``q`` (all of them for an empty ``q``)."""
    if kind in ("contract", "project", "quote", "invoice"):
        names = {c.id: c.name for c in db.scalars(select(CrmClient))}  # an archived one keeps it
        named = {
            "contract": _contracts,
            "project": _projects,
            "quote": _quotes,
            "invoice": _invoices,
        }
        return named[kind](db, q, names)
    plain = {
        "client": _clients,
        "order": _orders,
        "bid": _bids,
        "agent": _agents,
        "product": _products,
        "supplier": _suppliers,
    }
    return plain[kind](db, q)


def search(db: Session, org: Organization, user: User, q: str | None, limit: int) -> SearchOut:
    """The records holding every word of ``q``, ``limit`` of each kind at most, in the order a
    person looks for them. Without the prices: neither quote, invoice, order nor supplier."""
    if not normalize_name(q or ""):
        return SearchOut(items=[], more=[])
    assert q is not None
    kinds: list[SearchKind] = ["client", "contract", "project"]
    if user.can_see_prices:
        kinds += ["quote", "invoice", "order"]
    if has_module(org, "reponse"):
        kinds.append("bid")
    kinds += ["agent", "product"]
    if user.can_see_prices:
        kinds.append("supplier")
    items: list[SearchItemOut] = []
    more: list[SearchKind] = []
    for kind in kinds:
        for n, item in enumerate(by_kind(db, kind, q)):
            if n == limit:
                more.append(item.kind)
                break
            items.append(item)
    return SearchOut(items=items, more=more)
