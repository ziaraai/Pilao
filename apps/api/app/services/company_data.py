"""What the company says of itself, as the AI is given it (schemas/company_profile.schema.json):
only what it typed or confirmed (CLAUDE.md §5.1). Nobody is named without their agreement, and
a client without its own is cited without its contact (ADR-099)."""

import uuid
from collections import defaultdict
from collections.abc import Iterable, Sequence
from datetime import date
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.db.models import (
    Certification,
    CompanyFact,
    CompanyPerson,
    CompanyProduct,
    CompanyProfile,
    CompanyReference,
    Equipment,
    HumanResource,
    Organization,
)
from app.domain.essentials import USUAL_COMMITMENTS
from app.domain.memoir_checks import marker_key
from app.domain.promises import Promise, already_promised, measures
from app.domain.trades import TRADES
from app.domain.vault import PERSON, paris_today
from app.services.vault import usable_documents

PERSON_ROLES = {
    "site_manager": "Responsable de chantier",
    "deputy": "Suppléant",
    "team_leader": "Chef d'équipe",
    "other": "Encadrement",
}
OWNERSHIP = {"owned": "en propriété", "rented": "en location"}
# a client who refused is cited nowhere
CITABLE = or_(CompanyReference.citation.is_(None), CompanyReference.citation != "no")


def _said(**facts: Any) -> dict[str, Any]:
    return {k: v for k, v in facts.items() if v is not None and v != ""}


def people(db: Session) -> list[CompanyPerson]:
    """The site manager first, then the deputy, the team leaders and the others."""
    rows = db.scalars(select(CompanyPerson).order_by(CompanyPerson.created_at))
    return sorted(rows, key=lambda p: list(PERSON_ROLES).index(p.role))


def staff(db: Session) -> list[HumanResource]:
    """Nobody left in a qualification: the line says nothing."""
    rows = select(HumanResource).where(HumanResource.count > 0)
    return list(db.scalars(rows.order_by(HumanResource.created_at)))


def trainings(db: Session, org: Organization, today: date) -> list[tuple[str, int]]:
    """« SST », 3 people: from the certificates of the vault still valid, nobody named."""
    held: dict[str, tuple[str, set[str]]] = defaultdict(lambda: ("", set()))
    for doc in usable_documents(db, org, today):
        if doc.kind == PERSON and doc.training:
            name, who = held[marker_key(doc.training)]
            held[marker_key(doc.training)] = (
                name or doc.training,
                who | {marker_key(doc.person_name or "")},
            )
    return [(name, len(who)) for name, who in held.values()]


def contact_of(ref: CompanyReference) -> str | None:
    return ref.contact if ref.citation == "yes" else None


def company_data(db: Session, org: Organization) -> dict[str, Any]:
    profile = db.scalar(select(CompanyProfile))
    address = " ".join(x for x in (org.address_line, org.postal_code, org.city) if x) or None
    revenues = (
        [profile.revenue_y1_cents, profile.revenue_y2_cents, profile.revenue_y3_cents]
        if profile
        else []
    )
    facts = db.scalars(select(CompanyFact).order_by(CompanyFact.created_at)).all()
    return {
        "identity": {
            "name": org.name,
            "siret": org.siret,
            "legal_form": org.legal_form,
            "address": address,
            # the only total the memoir may write: the lines may count someone twice
            **({} if org.headcount is None else {"headcount": org.headcount}),
        },
        "trades": [TRADES[t].label for t in (profile.trades if profile else []) if t in TRADES],
        "departments": profile.departments if profile else [],
        "revenue_last_3_years_eur": [None if r is None else r / 100 for r in revenues],
        "management": [
            _said(
                role=PERSON_ROLES[p.role],
                name=p.name if p.agreed else None,
                job_title=p.job_title,
                years_total=p.years_total,
                years_company=p.years_company,
                diplomas=p.diplomas,
                worksites=p.worksites,
            )
            for p in people(db)
        ],
        "human_resources": [
            _said(
                qualification=h.qualification,
                count=h.count,
                status=h.status,
                description=h.description,
            )
            for h in staff(db)
        ],
        "trainings": [
            {"training": name, "people": n} for name, n in trainings(db, org, paris_today())
        ],
        "equipment": [
            _said(
                name=e.name,
                category=e.category,
                brand=e.brand,
                model=e.model,
                quantity=e.quantity,
                noise_db=e.noise_db,
                last_check_on=e.last_check_on.isoformat() if e.last_check_on else None,
                ownership=OWNERSHIP.get(e.ownership or ""),
            )
            for e in db.scalars(select(Equipment).order_by(Equipment.created_at))
        ],
        "products": [
            _said(
                name=p.name,
                brand=p.brand,
                reference=p.model,
                usage=p.usage,
                standard=p.standard,
                safety_sheet_date=p.sheet_date.isoformat() if p.sheet_date else None,
            )
            for p in db.scalars(select(CompanyProduct).order_by(CompanyProduct.created_at))
        ],
        "certifications": [
            {"name": c.name, "valid_until": c.valid_until.isoformat() if c.valid_until else None}
            for c in db.scalars(select(Certification).order_by(Certification.created_at))
        ],
        "commitments": [
            {"label": f.label, "value": f.value} for f in facts if f.kind == "commitment"
        ],
        "other_facts": [{"label": f.label, "value": f.value} for f in facts if f.kind == "other"],
    }


def cited_references(db: Session, ids: Sequence[uuid.UUID]) -> list[dict[str, Any]]:
    if not ids:
        return []
    refs = db.scalars(select(CompanyReference).where(CompanyReference.id.in_(ids), CITABLE))
    return [
        {
            "client": r.client_name,
            "client_type": "public" if r.client_type == "public" else "privé",
            "objet": r.title,
            "lieu": r.location,
            "année": r.year,
            "montant_eur_ht": None if r.amount_cents is None else r.amount_cents / 100,
            "durée_mois": r.duration_months,
            "description": r.description,
        }
        | _said(surface_m2=r.surface_m2, secteur=r.sector, contact=contact_of(r))
        for r in refs
    ]


def promises(db: Session) -> list[Promise]:
    return promises_in(db.scalars(select(CompanyFact).where(CompanyFact.kind == "commitment")))


def promises_in(rows: Iterable[CompanyFact]) -> list[Promise]:
    return [
        (
            Promise(f.value, USUAL_COMMITMENTS[f.key].about)
            if f.key in USUAL_COMMITMENTS
            else Promise.of(f.label, f.value)
        )
        for f in rows
        if f.kind == "commitment"
    ]


def without_promises(
    flags: Sequence[dict[str, Any]], held: Sequence[Promise]
) -> list[dict[str, Any]]:
    """The flags of a chapter without the promises already accepted, nor what the model said of
    them in other words (a commitment found nowhere in the text has no ``term``)."""

    def text(flag: dict[str, Any]) -> str:
        return str(flag.get("text") or "")

    promised = [f for f in flags if f.get("type") == "commitment"]
    accepted = [f for f in promised if already_promised(text(f), held)]
    figures = {m for f in accepted for m in measures(text(f))}
    accepted += [
        f
        for f in promised
        if not f.get("term") and measures(text(f)) and measures(text(f)) <= figures
    ]
    return [f for f in flags if f not in accepted]
