import logging
import uuid
from typing import Any

from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.core.errors import ApiError
from app.db.base import Base
from app.db.models import (
    AuditLog,
    Certification,
    CompanyProfile,
    CompanyReference,
    Equipment,
    File,
    HumanResource,
    Organization,
)
from app.domain import completeness
from app.domain.trades import defaults_for
from app.modules import has_module
from app.schemas.profile import CompanyIn, ProfileIn
from app.workers.queue import JobQueue

logger = logging.getLogger("pilao.profile")

# Single place that must be extended when a business table joins the completeness score.
_COUNTED = {
    "human_resources": HumanResource,
    "equipment": Equipment,
    "certifications": Certification,
    "references": CompanyReference,
}


def get_or_create_profile(db: Session, org: Organization) -> CompanyProfile:
    profile = db.scalar(select(CompanyProfile))  # tenant-filtered
    if profile is None:
        # The first screens load several profile endpoints in parallel: a plain INSERT would
        # make all but one of them fail on uq_company_profiles_org_id.
        db.execute(
            pg_insert(CompanyProfile)
            .values(org_id=org.id)
            .on_conflict_do_nothing(index_elements=[CompanyProfile.org_id])
        )
        profile = db.scalars(select(CompanyProfile)).one()
    return profile


def audit(
    db: Session,
    user_id: uuid.UUID,
    action: str,
    entity: str,
    entity_id: uuid.UUID | None = None,
    meta: dict[str, Any] | None = None,
) -> None:
    db.add(
        AuditLog(
            user_id=user_id, action=action, entity=entity, entity_id=entity_id, meta=meta or {}
        )
    )


def compute_completeness(
    db: Session, org: Organization, profile: CompanyProfile
) -> completeness.Completeness:
    counts = {k: db.scalar(select(func.count()).select_from(m)) or 0 for k, m in _COUNTED.items()}
    revenues = (profile.revenue_y1_cents, profile.revenue_y2_cents, profile.revenue_y3_cents)
    return completeness.compute(
        completeness.Facts(
            has_address=bool(org.address_line and org.postal_code and org.city),
            has_naf=bool(org.naf_code),
            trades=len(profile.trades),
            cpv_or_keywords=len(profile.cpv_codes) + len(profile.keywords_include),
            departments=len(profile.departments),
            revenue_years=sum(r is not None for r in revenues),
            human_resources=counts["human_resources"],
            equipment=counts["equipment"],
            certifications=counts["certifications"],
            references=counts["references"],
        ),
        watch=has_module(org, "veille"),
    )


def refresh_completeness(db: Session, org: Organization) -> completeness.Completeness:
    profile = get_or_create_profile(db, org)  # its SELECT autoflushes pending writes
    result = compute_completeness(db, org, profile)
    profile.completeness_pct = result.pct
    return result


def update_profile(
    db: Session,
    org: Organization,
    user_id: uuid.UUID,
    data: ProfileIn,
    queue: JobQueue | None = None,
) -> tuple[CompanyProfile, completeness.Completeness]:
    profile = get_or_create_profile(db, org)
    values = data.model_dump(exclude={"apply_trade_defaults"})
    if data.apply_trade_defaults and data.trades:
        cpv, keywords = defaults_for(data.trades)
        values["cpv_codes"] = list(dict.fromkeys([*values["cpv_codes"], *cpv]))
        # An explicitly excluded keyword wins over a trade default (ADR-010: never both).
        excluded = {k.lower() for k in values["keywords_exclude"]}
        keywords = [k for k in keywords if k.lower() not in excluded]
        values["keywords_include"] = list(dict.fromkeys([*values["keywords_include"], *keywords]))
    for key, value in values.items():
        setattr(profile, key, value)
    audit(db, user_id, "update", "company_profile", profile.id)
    result = refresh_completeness(db, org)
    db.commit()
    if queue is not None:  # US-1.2 CA4: open notices are filtered and scored again
        try:
            queue.enqueue_rematch_org(org.id)
        except Exception:
            logger.exception("could not enqueue the rematch of %s", org.id)
    return profile, result


def ensure_files_belong_to_org(db: Session, *file_ids: uuid.UUID | None) -> None:
    """Reject references to files of another organization (the scoped session hides them)."""
    for file_id in file_ids:
        if file_id is not None and db.get(File, file_id) is None:
            raise ApiError(422, "unknown_file", "Fichier introuvable.")


# ---------- a line of the profile: staff, equipment, certificate, reference ------------------


def _files_of(data: BaseModel) -> list[uuid.UUID | None]:
    one = [getattr(data, field, None) for field in ("spec_file_id", "file_id")]
    return [*one, *getattr(data, "photo_file_ids", [])]


def _save_item(
    db: Session, org: Organization, user_id: uuid.UUID, item: Any, data: BaseModel, action: str
) -> None:
    ensure_files_belong_to_org(db, *_files_of(data))
    # An update changes only the fields it carries: « Modifier » sends the columns of the
    # table, and must keep the attached file, the photos and the rest as they were.
    for key, value in data.model_dump(exclude_unset=action == "update").items():
        setattr(item, key, value)
    db.add(item)
    db.flush()
    audit(db, user_id, action, item.__tablename__, item.id)
    refresh_completeness(db, org)
    db.commit()


def add_item(
    db: Session, org: Organization, user_id: uuid.UUID, model: type[Base], data: BaseModel
) -> Any:
    item = model()
    _save_item(db, org, user_id, item, data, "create")
    return item


def change_item(
    db: Session, org: Organization, user_id: uuid.UUID, item: Any, data: BaseModel
) -> None:
    _save_item(db, org, user_id, item, data, "update")


def delete_item(db: Session, org: Organization, user_id: uuid.UUID, item: Any) -> None:
    db.delete(item)
    audit(db, user_id, "delete", item.__tablename__, item.id)
    db.flush()
    refresh_completeness(db, org)
    db.commit()


# ---------- the company ----------------------------------------------------------------------


def update_company(db: Session, org: Organization, user_id: uuid.UUID, data: CompanyIn) -> None:
    if data.logo_file_id is not None:
        logo = db.get(File, data.logo_file_id)
        if logo is None:
            raise ApiError(422, "unknown_file", "Fichier introuvable.")
        if logo.mime not in ("image/png", "image/jpeg"):
            raise ApiError(422, "logo_not_image", "Le logo doit être une image PNG ou JPEG.")
    for key, value in data.model_dump().items():
        setattr(org, key, value)
    db.add(AuditLog(user_id=user_id, action="update", entity="organization", entity_id=org.id))
    db.commit()
