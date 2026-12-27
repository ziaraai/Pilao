"""The profile and the CRM, one source (US-1.8, ADR-099).

With the CRM, the stock, the team, the contracts and the finished works are the source. The
profile proposes what it finds there and takes it on a click; the line keeps a link and is
written again at each change of its source. The memoir and the documents read the profile only.
Nothing here commits, except the clicks of the company (accept, dismiss, again).
"""

import uuid
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy import delete, func, or_, select
from sqlalchemy.orm import Session

from app.core.errors import ApiError
from app.db.lookup import by_id
from app.db.models import (
    CompanyProduct,
    CompanyReference,
    CrmAgent,
    CrmClient,
    CrmContract,
    CrmProduct,
    CrmProject,
    CrmSite,
    CrmVisit,
    Equipment,
    HumanResource,
    Organization,
    ProfileSourceDismissal,
    Quote,
    User,
)
from app.domain.company_sources import (
    MACHINE_FIELDS,
    PRODUCT_FIELDS,
    contract_period,
    contracts_text,
    months_between,
    same_thing,
)
from app.domain.places import department_of
from app.domain.vault import paris_today
from app.schemas.profile import CrmProposalOut, CrmProposalsOut
from app.services.profile import audit, dismiss_source, refresh_completeness

GONE = "Cette proposition n'existe plus : la page a changé."
ZERO = Decimal(0)
Line = Equipment | CompanyProduct


# ---------- the team ------------------------------------------------------------------------


@dataclass(frozen=True)
class Staff:
    label: str
    count: int
    status: str | None


def _staff(db: Session) -> tuple[dict[str, Staff], int]:
    """The active agents by qualification, and how many have none."""
    names: dict[str, Counter[str]] = {}
    types: dict[str, list[str | None]] = {}
    without = 0
    query = select(CrmAgent).where(CrmAgent.archived_at.is_(None)).order_by(CrmAgent.created_at)
    for agent in db.scalars(query):
        if not agent.qualification:
            without += 1
            continue
        key = same_thing(agent.qualification)
        names.setdefault(key, Counter())[agent.qualification] += 1
        types.setdefault(key, []).append(agent.contract_type)
    staff = {
        key: Staff(names[key].most_common(1)[0][0], len(kinds), contracts_text(kinds))
        for key, kinds in types.items()
    }
    return staff, without


def sync_team(db: Session) -> None:
    """An agent came, left or changed: the lines counted in the team say it."""
    linked = list(
        db.scalars(select(HumanResource).where(HumanResource.crm_qualification.is_not(None)))
    )
    if not linked:
        return
    db.flush()
    staff, _ = _staff(db)
    for row in linked:
        found = staff.get(row.crm_qualification or "")
        row.count = found.count if found else 0
        row.status = found.status if found else None


# ---------- the stock -----------------------------------------------------------------------


def _model(product: CrmProduct) -> type[Equipment] | type[CompanyProduct]:
    return Equipment if product.kind == "equipment" else CompanyProduct


def copy(line: Line, product: CrmProduct) -> None:
    """The line says what the article says."""
    line.crm_product_id = product.id
    if isinstance(line, Equipment):
        for field in MACHINE_FIELDS:
            setattr(line, field, getattr(product, field))
        line.spec_file_id = product.sheet_file_id
        line.quantity = int(product.stock_qty) if product.stock_qty > ZERO else None
    else:
        for field in PRODUCT_FIELDS:
            setattr(line, field, getattr(product, field))
        line.sheet_file_id = product.sheet_file_id


def complete(product: CrmProduct, line: Line) -> None:
    """What the profile knew and the article does not is kept in the article."""
    machine = isinstance(line, Equipment)
    for field in MACHINE_FIELDS if machine else PRODUCT_FIELDS:
        if getattr(product, field) is None:
            setattr(product, field, getattr(line, field))
    if product.sheet_file_id is None:
        product.sheet_file_id = line.spec_file_id if machine else line.sheet_file_id  # type: ignore[union-attr]


def lines(db: Session) -> list[Line]:
    """The machines, then the products of the profile, the oldest first."""
    return [
        *db.scalars(select(Equipment).order_by(Equipment.created_at)),
        *db.scalars(select(CompanyProduct).order_by(CompanyProduct.created_at)),
    ]


def line_of(db: Session, product: CrmProduct) -> Line | None:
    return db.scalar(select(Equipment).where(Equipment.crm_product_id == product.id)) or db.scalar(
        select(CompanyProduct).where(CompanyProduct.crm_product_id == product.id)
    )


def sync_product(db: Session, product: CrmProduct) -> None:
    """An article changed: its line in the profile too. Archived, the company no longer has it."""
    line = line_of(db, product)
    if line is None:
        return
    model = _model(product)
    if product.archived_at is not None or not isinstance(line, model):
        db.delete(line)
        db.flush()
        if product.archived_at is not None:
            return
        line = model(name=product.name)  # a machine that was a product, or the other way
        db.add(line)
    copy(line, product)


def _take_product(db: Session, product: CrmProduct) -> None:
    line = _same_line(db, product)
    if line is not None:
        complete(product, line)
    else:
        line = _model(product)(name=product.name)
        db.add(line)
    copy(line, product)
    db.flush()


def _same_line(db: Session, product: CrmProduct) -> Line | None:
    """The line the company typed for this article, whatever its spelling."""
    model, wanted = _model(product), same_thing(product.name)
    free = (r for r in lines(db) if r.crm_product_id is None and isinstance(r, model))
    return next((r for r in free if same_thing(r.name) == wanted), None)


def _product_text(product: CrmProduct) -> str | None:
    named = " ".join(filter(None, (product.brand, product.model)))
    if product.kind == "equipment":
        stock = f"{int(product.stock_qty)} en stock" if product.stock_qty > ZERO else None
        return ", ".join(filter(None, (named, stock))) or None
    return ", ".join(filter(None, (named, product.usage, product.standard))) or None


# ---------- the contracts and the finished works ----------------------------------------------

Work = CrmContract | CrmProject


def _reference_values(db: Session, works: Sequence[Work]) -> dict[uuid.UUID, dict[str, Any]]:
    """What each contract or finished work says as a reference."""
    clients = by_id(db, CrmClient, [w.client_id for w in works])
    sites = by_id(db, CrmSite, [w.site_id for w in works])
    projects = [w for w in works if isinstance(w, CrmProject)]
    quotes = by_id(db, Quote, [p.quote_id for p in projects])
    last_days: dict[uuid.UUID, date] = {}
    if projects:
        done = (
            select(CrmVisit.project_id, func.max(CrmVisit.day))
            .where(CrmVisit.project_id.in_([p.id for p in projects]), CrmVisit.status == "done")
            .group_by(CrmVisit.project_id)
        )
        last_days = {pid: day for pid, day in db.execute(done) if pid is not None}
    today = paris_today()
    out: dict[uuid.UUID, dict[str, Any]] = {}
    for work in works:
        client = clients[work.client_id]
        place = sites.get(work.site_id) if work.site_id else None
        at = place if place is not None and place.city else client
        values: dict[str, Any] = {
            "client_name": client.name,
            "client_type": "public" if client.kind == "public" else "private",
            "title": work.title,
            "location": at.city,
            "department": department_of(at.postal_code),
        }
        if isinstance(work, CrmContract):
            over = work.ends_on is not None and work.ends_on < today and not work.tacit_renewal
            running = work.status == "active" and not over
            last = today if running or work.ends_on is None else min(work.ends_on, today)
            values |= {
                "amount_cents": work.annual_price_cents or None,
                "year": last.year,
                "duration_months": (
                    months_between(work.starts_on, work.ends_on)
                    if work.ends_on is not None and not running
                    else None
                ),
                "description": contract_period(work.starts_on, work.ends_on, running),
            }
        else:
            quote = quotes.get(work.quote_id) if work.quote_id else None
            day = last_days.get(work.id)
            values |= {
                "amount_cents": quote.total_ht_cents if quote is not None else None,
                "year": day.year if day else None,
            }
        out[work.id] = values
    return out


Watched = list[tuple[CompanyReference, Work, dict[str, Any]]]


def watch_references(
    db: Session, *, work: Work | None = None, client: CrmClient | None = None
) -> Watched:
    """The references taken from a contract, a work or all those of a client, with what their
    source says before it changes (``follow_references`` after)."""
    query = select(CompanyReference)
    if work is not None:
        link = (
            CompanyReference.crm_contract_id
            if isinstance(work, CrmContract)
            else CompanyReference.crm_project_id
        )
        query = query.where(link == work.id)
    elif client is not None:
        contracts = select(CrmContract.id).where(CrmContract.client_id == client.id)
        projects = select(CrmProject.id).where(CrmProject.client_id == client.id)
        query = query.where(
            or_(
                CompanyReference.crm_contract_id.in_(contracts),
                CompanyReference.crm_project_id.in_(projects),
            )
        )
    refs = list(db.scalars(query))
    if not refs:
        return []
    works: dict[uuid.UUID, Work] = {
        **by_id(db, CrmContract, [r.crm_contract_id for r in refs]),
        **by_id(db, CrmProject, [r.crm_project_id for r in refs]),
    }
    said = _reference_values(db, list(works.values()))
    return [
        (r, works[source], said[source])
        for r in refs
        if (source := r.crm_contract_id or r.crm_project_id) is not None
    ]


def follow_references(db: Session, watched: Watched) -> None:
    """What the company did not change in its reference follows the source."""
    if not watched:
        return
    db.flush()
    now = _reference_values(db, [work for _, work, _ in watched])
    for ref, work, before in watched:
        for field, value in now[work.id].items():
            if getattr(ref, field) == before[field]:
                setattr(ref, field, value)


def _take_reference(db: Session, work: Work) -> None:
    values = _reference_values(db, [work])[work.id]
    ref = _own_references(db).get(_key(values["client_name"], values["title"]))
    if ref is None:
        ref = CompanyReference(**values)
        db.add(ref)
    else:
        for field, value in values.items():
            if getattr(ref, field) is None:
                setattr(ref, field, value)
    if isinstance(work, CrmContract):
        ref.crm_contract_id = work.id
    else:
        ref.crm_project_id = work.id
    db.flush()


def _key(client: str, title: str) -> tuple[str, str]:
    return same_thing(client), same_thing(title)


def _own_references(db: Session) -> dict[tuple[str, str], CompanyReference]:
    """The references the company typed, by client and object."""
    rows = db.scalars(
        select(CompanyReference).where(
            CompanyReference.crm_contract_id.is_(None), CompanyReference.crm_project_id.is_(None)
        )
    )
    return {_key(r.client_name, r.title): r for r in rows}


# ---------- what the profile proposes ---------------------------------------------------------


def _proposed_works(db: Session) -> list[Work]:
    taken = select(CompanyReference.crm_contract_id).where(
        CompanyReference.crm_contract_id.is_not(None)
    )
    done = select(CompanyReference.crm_project_id).where(
        CompanyReference.crm_project_id.is_not(None)
    )
    contracts = db.scalars(
        select(CrmContract)
        .where(CrmContract.id.not_in(taken), CrmContract.starts_on <= paris_today())
        .order_by(CrmContract.starts_on.desc())
    )
    projects = db.scalars(
        select(CrmProject)
        .where(CrmProject.id.not_in(done), CrmProject.status == "done")
        .order_by(CrmProject.created_at.desc())
    )
    return [*contracts, *projects]


def _source(item: CrmProduct | Work) -> str:
    kind = {CrmProduct: "product", CrmContract: "contract", CrmProject: "project"}[type(item)]
    return f"{kind}:{item.id}"


def _all(db: Session) -> tuple[list[CrmProposalOut], int]:
    out: list[CrmProposalOut] = []
    staff, without = _staff(db)
    rows = list(db.scalars(select(HumanResource)))
    counted = {r.crm_qualification for r in rows}
    own = {same_thing(r.qualification): r.qualification for r in rows if not r.crm_qualification}
    for key, one in staff.items():
        if key not in counted:
            people = f"{one.count} personne{'s' if one.count > 1 else ''}"
            detail = ", ".join(filter(None, (people, one.status)))
            out.append(
                CrmProposalOut(
                    source=f"team:{key}",
                    kind="staff",
                    title=one.label,
                    detail=detail,
                    existing=own.get(key),
                )
            )
    held = lines(db)
    linked = {line.crm_product_id for line in held}
    free = {(type(n), same_thing(n.name)): n.name for n in held if n.crm_product_id is None}
    articles = select(CrmProduct).where(CrmProduct.archived_at.is_(None))
    for product in db.scalars(articles.order_by(func.lower(CrmProduct.name))):
        if product.id not in linked:
            out.append(
                CrmProposalOut(
                    source=_source(product),
                    kind="equipment" if product.kind == "equipment" else "product",
                    title=product.name,
                    detail=_product_text(product),
                    existing=free.get((_model(product), same_thing(product.name))),
                )
            )
    works = _proposed_works(db)
    said = _reference_values(db, works)
    typed = _own_references(db) if works else {}
    for work in works:
        values = said[work.id]
        same = typed.get(_key(values["client_name"], values["title"]))
        what = " · ".join(filter(None, (values["client_name"], values.get("description"))))
        out.append(
            CrmProposalOut(
                source=_source(work),
                kind="reference",
                title=work.title,
                detail=what,
                amount_cents=values["amount_cents"],
                existing=same.title if same else None,
            )
        )
    return out, without


def proposals(db: Session) -> CrmProposalsOut:
    dismissed = set(db.scalars(select(ProfileSourceDismissal.source)))
    found, without = _all(db)
    return CrmProposalsOut(
        items=[p for p in found if p.source not in dismissed],
        dismissed=sum(p.source in dismissed for p in found),
        agents_without_qualification=without,
    )


def accept(db: Session, org: Organization, user: User, sources: Sequence[str]) -> CrmProposalsOut:
    known = {p.source for p in _all(db)[0]}
    if any(source not in known for source in sources):
        raise ApiError(404, "not_found", GONE)
    for source in dict.fromkeys(sources):
        kind, _, key = source.partition(":")
        if kind == "team":
            _take_staff(db, key)
        elif kind == "product":
            _take_product(db, db.get_one(CrmProduct, uuid.UUID(key)))
        else:
            work_id = uuid.UUID(key)
            contract = db.get(CrmContract, work_id) if kind == "contract" else None
            _take_reference(db, contract or db.get_one(CrmProject, work_id))
        db.execute(delete(ProfileSourceDismissal).where(ProfileSourceDismissal.source == source))
    audit(db, user.id, "take_from_crm", "company_profile", meta={"sources": list(sources)})
    refresh_completeness(db, org)
    db.commit()
    return proposals(db)


def _take_staff(db: Session, key: str) -> None:
    one = _staff(db)[0][key]
    rows = db.scalars(select(HumanResource).where(HumanResource.crm_qualification.is_(None)))
    row = next((r for r in rows if same_thing(r.qualification) == key), None)
    if row is None:
        row = HumanResource(qualification=one.label, count=one.count)
        db.add(row)
    row.crm_qualification, row.count, row.status = key, one.count, one.status
    db.flush()


def dismiss(db: Session, user: User, sources: Iterable[str]) -> CrmProposalsOut:
    """« Ne pas reprendre »: not proposed again until the company asks."""
    known = {p.source for p in _all(db)[0]}
    for source in dict.fromkeys(sources):
        if source in known:
            dismiss_source(db, source)
    audit(db, user.id, "leave_in_crm", "company_profile")
    db.commit()
    return proposals(db)


def propose_again(db: Session) -> CrmProposalsOut:
    db.execute(delete(ProfileSourceDismissal))
    db.commit()
    return proposals(db)
