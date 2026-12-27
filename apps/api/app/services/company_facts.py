"""What a company says of itself once for every tender (US-1.8, ADR-099): the promises it keeps
and the 8 pieces of information almost every buyer asks."""

from datetime import UTC, date, datetime

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.errors import ApiError
from app.db.models import (
    CompanyFact,
    CompanyPerson,
    CompanyProduct,
    CompanyReference,
    Equipment,
    HumanResource,
    Organization,
    User,
)
from app.domain.essentials import USUAL_COMMITMENTS, Held, essentials
from app.schemas.profile import CommitmentOut, EssentialOut, EssentialsOut
from app.services.profile import audit, get_or_create_profile
from app.services.vault import usable_documents


def _usual(db: Session) -> dict[str, CompanyFact]:
    rows = db.scalars(select(CompanyFact).where(CompanyFact.key.is_not(None)))
    return {str(row.key): row for row in rows}


def commitments(db: Session) -> list[CommitmentOut]:
    said = _usual(db)
    return [
        CommitmentOut(
            key=key,
            label=usual.label,
            example=usual.example,
            value=said[key].value if key in said else None,
        )
        for key, usual in USUAL_COMMITMENTS.items()
    ]


def commit_to(db: Session, user: User, key: str, value: str | None) -> list[CommitmentOut]:
    """The company accepts to keep ``value`` on its markets; nothing takes the promise back."""
    usual = USUAL_COMMITMENTS.get(key)
    if usual is None:
        raise ApiError(404, "not_found", "Engagement inconnu.")
    row = _usual(db).get(key)
    if value:
        if row is None:
            row = CompanyFact(kind="commitment", key=key, label=usual.label, value=value)
            db.add(row)
        row.value = value
    elif row is not None:
        db.delete(row)
    audit(db, user.id, "update", "company_fact", meta={"key": key, "value": value or ""})
    db.commit()
    return commitments(db)


def _held(db: Session, org: Organization, today: date) -> Held:
    def count(*rules: object) -> int:
        return db.scalar(select(func.count()).where(*rules)) or 0  # type: ignore[arg-type]

    profile = get_or_create_profile(db, org)
    years = (profile.revenue_y1_cents, profile.revenue_y2_cents, profile.revenue_y3_cents)
    named = or_(Equipment.brand.is_not(None), Equipment.model.is_not(None))
    return Held(
        site_managers=count(CompanyPerson.role == "site_manager"),
        deputies=count(CompanyPerson.role == "deputy"),
        staff=count(HumanResource.count > 0),
        references=count(CompanyReference.id.is_not(None)),
        references_with_contact=count(CompanyReference.contact.is_not(None)),
        insurance=any(d.kind == "insurance_rc_pro" for d in usable_documents(db, org, today)),
        revenue_years=sum(y is not None for y in years),
        machines=count(Equipment.id.is_not(None)),
        machines_known=count(named, Equipment.noise_db.is_not(None)),
        products=count(CompanyProduct.id.is_not(None)),
        products_with_sheet=count(CompanyProduct.sheet_file_id.is_not(None)),
        commitments=frozenset(_usual(db)),
    )


def essentials_of(db: Session, org: Organization, today: date) -> EssentialsOut:
    profile = get_or_create_profile(db, org)
    items = [EssentialOut.model_validate(e) for e in essentials(_held(db, org, today))]
    return EssentialsOut(hidden=profile.essentials_hidden_at is not None, items=items)


def hide_essentials(db: Session, org: Organization, hidden: bool) -> None:
    """« Plus tard »: the card folds for the whole company, and can be opened again."""
    get_or_create_profile(db, org).essentials_hidden_at = datetime.now(UTC) if hidden else None
    db.commit()
