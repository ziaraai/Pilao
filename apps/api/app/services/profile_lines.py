"""One line of a list of the profile, given by a file or by a Word (ADR-101): the same checks as
a line typed by hand, the line it repeats found again, and the stock completed when the line
comes from there."""

import uuid
from collections.abc import Mapping, Sequence
from typing import Any, Literal

from fastapi.exceptions import RequestValidationError
from pydantic import BaseModel, ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import ApiError
from app.db.models import (
    CompanyPerson,
    CompanyProduct,
    CompanyReference,
    CrmProduct,
    Equipment,
    HumanResource,
    Organization,
    User,
)
from app.domain.company_sources import MACHINE_FIELDS, PRODUCT_FIELDS, same_thing
from app.domain.quick_read import Known, same_line
from app.modules import has_module
from app.schemas.profile import (
    CompanyProductIn,
    EquipmentIn,
    HumanResourceIn,
    PersonIn,
    ReferenceIn,
)
from app.services import profile as profile_svc
from app.services.profile_sources import sync_product
from app.storage.objects import ObjectStorage

LineKind = Literal["person", "staff", "equipment", "product", "reference"]
MODELS: dict[LineKind, tuple[Any, type[BaseModel]]] = {
    "person": (CompanyPerson, PersonIn),
    "staff": (HumanResource, HumanResourceIn),
    "equipment": (Equipment, EquipmentIn),
    "product": (CompanyProduct, CompanyProductIn),
    "reference": (CompanyReference, ReferenceIn),
}
FILE_FIELD = {"equipment": "spec_file_id", "product": "sheet_file_id", "person": "cv_file_id"}
NO_LINE = "Cette ligne n'est plus dans votre profil : ajoutez-en une nouvelle."


def lines_of(db: Session, kind: LineKind) -> list[Any]:
    model = MODELS[kind][0]
    return list(db.scalars(select(model).order_by(model.created_at)))


def name_of(kind: LineKind, line: Any) -> str:
    field = {"staff": "qualification", "reference": "client_name"}.get(kind, "name")
    return str(getattr(line, field))


def in_stock(line: Any) -> bool:
    return getattr(line, "origin", None) == "stock"


def same(kind: LineKind, values: Mapping[str, Any], lines: Sequence[Any]) -> Any | None:
    """The line of the profile that is about the same thing."""
    match kind:
        case "equipment" | "product" | "person":
            known = [
                Known(x.id, x.name, getattr(x, "brand", None), getattr(x, "model", None))
                for x in lines
            ]
            found = same_line(kind, values, known)
            return next((x for x in lines if x.id == found), None)
        case "staff":
            wanted = same_thing(str(values.get("qualification") or ""))
            return next((x for x in lines if same_thing(x.qualification) == wanted), None)
        case "reference":
            key = [same_thing(str(values.get(f) or "")) for f in ("client_name", "title")]
            return next(
                (x for x in lines if [same_thing(x.client_name), same_thing(x.title)] == key), None
            )


def form_of(kind: LineKind, line: Mapping[str, Any]) -> BaseModel:
    """The same checks, said the same way, as a line typed by hand."""
    try:
        return MODELS[kind][1].model_validate(dict(line))
    except ValidationError as exc:
        raise RequestValidationError(
            [{**error, "loc": ("body", *error["loc"])} for error in exc.errors()]
        ) from None


def write(
    db: Session,
    org: Organization,
    user: User,
    kind: LineKind,
    form: BaseModel,
    into: uuid.UUID | None,
    storage: ObjectStorage,
) -> Any:
    """A new line, or the one it completes: only the fields given change."""
    model = MODELS[kind][0]
    if into is None:
        return profile_svc.add_item(db, org, user, model, form)
    line = db.get(model, into)
    if line is None:
        raise ApiError(404, "no_line", NO_LINE)
    if in_stock(line) and has_module(org, "crm"):
        _complete_stock(db, org, user, line, form)
    else:
        profile_svc.change_item(db, org, user, line, form, storage)
    return line


def _complete_stock(
    db: Session, org: Organization, user: User, line: Equipment | CompanyProduct, form: BaseModel
) -> None:
    """The line follows an article of the stock: the article is completed, the line says it."""
    machine = isinstance(line, Equipment)
    file_field = FILE_FIELD["equipment" if machine else "product"]
    values = form.model_dump(exclude_unset=True)
    profile_svc.ensure_files_belong_to_org(db, values.get(file_field))
    article = db.get_one(CrmProduct, line.crm_product_id)
    for field in MACHINE_FIELDS if machine else PRODUCT_FIELDS:
        if field in values:
            setattr(article, field, values[field])
    if file_field in values:
        article.sheet_file_id = values[file_field]
    sync_product(db, article)
    db.flush()
    profile_svc.audit(db, user.id, "update", "crm_product", article.id)
    profile_svc.refresh_completeness(db, org)
    db.commit()
