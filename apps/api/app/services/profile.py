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
    CompanyPerson,
    CompanyProduct,
    CompanyProfile,
    CompanyReference,
    Equipment,
    File,
    HumanResource,
    Organization,
    ProfileSourceDismissal,
    User,
)
from app.domain import completeness
from app.domain.trades import defaults_for
from app.modules import has_module
from app.schemas.profile import CompanyIn, CompanyProductIn, EquipmentIn, ProfileIn
from app.services import files as files_svc
from app.storage.objects import ObjectStorage
from app.workers.queue import JobQueue

logger = logging.getLogger("pilao.profile")

# Single place that must be extended when a business table joins the completeness score.
_COUNTED = {
    "human_resources": HumanResource,
    "equipment": Equipment,
    "certifications": Certification,
    "references": CompanyReference,
}

STOCK_LINE = "Cette ligne vient de votre stock : changez-la dans le CRM, page Stock."
TEAM_LINE = "Ces personnes sont comptées dans votre équipe : changez-les dans le CRM, page Équipe."
# Only an account that sees the prices reads and writes them (ADR-066, ADR-099)
_TURNOVER = frozenset(f"{what}_y{n}_cents" for what in ("revenue", "activity") for n in (1, 2, 3))
_AMOUNTS: dict[type[Base], frozenset[str]] = {CompanyReference: frozenset({"amount_cents"})}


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
    user: User,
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
    # the turnover changes only when it is sent, by an account that sees it
    kept = _TURNOVER - data.model_fields_set if user.can_see_prices else _TURNOVER
    for key, value in values.items():
        if key not in kept:
            setattr(profile, key, value)
    audit(db, user.id, "update", "company_profile", profile.id)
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
    fields = ("spec_file_id", "file_id", "cv_file_id", "sheet_file_id")
    return [
        *(getattr(data, field, None) for field in fields),
        *getattr(data, "photo_file_ids", []),
    ]


def _write(user: User, item: Any, values: dict[str, Any]) -> None:
    unseen = frozenset() if user.can_see_prices else _AMOUNTS.get(type(item), frozenset())
    for key, value in values.items():
        if key not in unseen:
            setattr(item, key, value)


# What the CRM holds of a line taken from it (ADR-099): changed there, never here.
_HELD: dict[type[Base], tuple[frozenset[str], str]] = {
    HumanResource: (frozenset({"qualification", "count", "status"}), TEAM_LINE),
    Equipment: (frozenset(EquipmentIn.model_fields), STOCK_LINE),
    CompanyProduct: (frozenset(CompanyProductIn.model_fields), STOCK_LINE),
}


def _keep_source(org: Organization, item: Any, values: dict[str, Any]) -> None:
    """A line of the CRM is not changed here; without the module, it is the profile's again."""
    held = _HELD.get(type(item))
    if held is None or item.origin is None:
        return
    fields, where = held
    if all(values[f] == getattr(item, f) for f in fields & values.keys()):
        return
    if has_module(org, "crm"):
        raise ApiError(409, "from_crm", where)
    if isinstance(item, HumanResource):
        item.crm_qualification = None
    else:
        item.crm_product_id = None


def _source_of(item: Any) -> str | None:
    if isinstance(item, HumanResource):
        return f"team:{item.crm_qualification}" if item.crm_qualification else None
    if isinstance(item, Equipment | CompanyProduct):
        return f"product:{item.crm_product_id}" if item.crm_product_id else None
    if isinstance(item, CompanyReference):
        if item.crm_contract_id:
            return f"contract:{item.crm_contract_id}"
        return f"project:{item.crm_project_id}" if item.crm_project_id else None
    return None


def dismiss_source(db: Session, source: str) -> None:
    """The profile no longer proposes it. Caller commits."""
    if db.scalar(select(ProfileSourceDismissal).where(ProfileSourceDismissal.source == source)):
        return
    db.add(ProfileSourceDismissal(source=source))
    db.flush()


def _saved(db: Session, org: Organization, user: User, item: Any, action: str) -> None:
    db.flush()
    audit(db, user.id, action, item.__tablename__, item.id)
    refresh_completeness(db, org)
    db.commit()


def _drop_cv(
    db: Session, user: User, file_id: uuid.UUID | None, storage: ObjectStorage | None
) -> None:
    """A CV is kept only while its person holds it."""
    record = db.get(File, file_id) if file_id else None
    if record is not None and storage is not None:
        files_svc.delete_file(db, user, record, storage)


def add_item(db: Session, org: Organization, user: User, model: type[Base], data: BaseModel) -> Any:
    ensure_files_belong_to_org(db, *_files_of(data))
    item = model()
    _write(user, item, data.model_dump())
    db.add(item)
    _saved(db, org, user, item, "create")
    return item


def change_item(
    db: Session,
    org: Organization,
    user: User,
    item: Any,
    data: BaseModel,
    storage: ObjectStorage | None = None,
) -> None:
    """Changes only the fields ``data`` carries: « Modifier » sends the columns of the table,
    and must keep the attached file, the photos and the rest as they were."""
    ensure_files_belong_to_org(db, *_files_of(data))
    cv = item.cv_file_id if isinstance(item, CompanyPerson) else None
    values = data.model_dump(exclude_unset=True)
    _keep_source(org, item, values)
    _write(user, item, values)
    _saved(db, org, user, item, "update")
    if cv is not None and cv != item.cv_file_id:
        _drop_cv(db, user, cv, storage)


def delete_item(
    db: Session,
    org: Organization,
    user: User,
    item: Any,
    storage: ObjectStorage | None = None,
) -> None:
    cv = item.cv_file_id if isinstance(item, CompanyPerson) else None
    if source := _source_of(item):  # taken out of the profile: not proposed again
        dismiss_source(db, source)
    db.delete(item)
    _saved(db, org, user, item, "delete")
    _drop_cv(db, user, cv, storage)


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
