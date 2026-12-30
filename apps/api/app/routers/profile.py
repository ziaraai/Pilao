import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, Response, UploadFile
from pydantic import BaseModel
from sqlalchemy import select

from app.core.deps import CurrentAuth, ScopedDb, require_module
from app.core.errors import ApiError
from app.db.base import Base
from app.db.models import (
    Certification,
    CompanyFact,
    CompanyPerson,
    CompanyProduct,
    CompanyReference,
    Equipment,
    HumanResource,
)
from app.domain.company import vat_number
from app.domain.trades import TRADES
from app.domain.vault import paris_today
from app.routers.files import Storage
from app.schemas.profile import (
    CertificationIn,
    CertificationOut,
    CommitmentIn,
    CommitmentOut,
    CompanyIn,
    CompanyOut,
    CompanyProductIn,
    CompanyProductOut,
    CompletenessOut,
    CrmProposalsOut,
    EquipmentIn,
    EquipmentOut,
    EssentialsIn,
    EssentialsOut,
    FactIn,
    FactOut,
    HeadcountIn,
    HeadcountOut,
    HumanResourceIn,
    HumanResourceOut,
    ImportErrorOut,
    ImportReportOut,
    PersonIn,
    PersonOut,
    ProfileIn,
    ProfileOut,
    ReferenceIn,
    ReferenceOut,
    SameLinesIn,
    SourcesIn,
    TradeOut,
)
from app.schemas.profile_prefill import AcceptIn, AcceptOut, ReadJobOut, SuggestionsOut
from app.services import company_facts as facts
from app.services import headcount
from app.services import means_import as means
from app.services import profile as svc
from app.services import profile_prefill as prefill
from app.services import profile_sources as sources
from app.services import reference_import as xl
from app.services import sheet_import as sheets
from app.workers.queue import JobQueue, get_job_queue

router = APIRouter(prefix="/profile", tags=["profile"])


@router.get("/trades")
def list_trades(_: CurrentAuth) -> list[TradeOut]:
    return [
        TradeOut(code=t.code, label=t.label, cpv_codes=list(t.cpv_codes), keywords=list(t.keywords))
        for t in TRADES.values()
    ]


@router.get("")
def get_profile(ctx: CurrentAuth, db: ScopedDb) -> ProfileOut:
    profile = svc.get_or_create_profile(db, ctx.org)
    result = svc.refresh_completeness(db, ctx.org)
    db.commit()
    return _profile_out(profile, result)


@router.put("")
def put_profile(
    data: ProfileIn,
    ctx: CurrentAuth,
    db: ScopedDb,
    queue: Annotated[JobQueue, Depends(get_job_queue)],
) -> ProfileOut:
    profile, result = svc.update_profile(db, ctx.org, ctx.user, data, queue)
    return _profile_out(profile, result)


def _company_out(org: Any) -> CompanyOut:
    return CompanyOut.model_validate(
        {**{k: getattr(org, k) for k in CompanyOut.model_fields if k != "vat_number"}}
        | {"vat_number": vat_number(org.siren)}
    )


@router.get("/company")
def get_company(ctx: CurrentAuth) -> CompanyOut:
    return _company_out(ctx.org)


@router.put("/company")
def put_company(data: CompanyIn, ctx: CurrentAuth, db: ScopedDb) -> CompanyOut:
    """Identity and layout used by DC1/DC2 and the Word export (logo, colour)."""
    svc.update_company(db, ctx.org, ctx.user.id, data)
    return _company_out(ctx.org)


@router.get("/completeness")
def get_completeness(ctx: CurrentAuth, db: ScopedDb) -> CompletenessOut:
    profile = svc.get_or_create_profile(db, ctx.org)
    result = svc.compute_completeness(db, ctx.org, profile)
    return CompletenessOut(pct=result.pct, missing=result.missing, missing_keys=result.missing_keys)


def _profile_out(profile: Any, result: Any) -> ProfileOut:
    return ProfileOut(
        **{k: getattr(profile, k) for k in ProfileOut.model_fields if k != "completeness"},
        completeness=CompletenessOut(
            pct=result.pct, missing=result.missing, missing_keys=result.missing_keys
        ),
    )


def add_crud(
    path: str,
    model: type[Base],
    body_in: type[BaseModel],
    body_out: type[BaseModel],
    listed: Any = None,  # which rows the list holds; all by default
) -> None:
    """Register list/create/get/update/delete for an org-owned entity under /profile/{path}.

    Every query goes through ``ScopedDb``: another organization's id simply yields a 404.
    """

    def get_or_404(db: ScopedDb, item_id: uuid.UUID) -> Any:
        item = db.get(model, item_id)
        if item is None:
            raise ApiError(404, "not_found", "Élément introuvable.")
        return item

    @router.get(f"/{path}", response_model=list[body_out], name=f"list_{path}")  # type: ignore[valid-type]
    def list_items(db: ScopedDb) -> Any:
        query = select(model).order_by(model.created_at)  # type: ignore[attr-defined]
        return db.scalars(query if listed is None else query.where(listed)).all()

    @router.post(f"/{path}", status_code=201, response_model=body_out, name=f"create_{path}")
    def create_item(data: body_in, db: ScopedDb, ctx: CurrentAuth) -> Any:  # type: ignore[valid-type]
        return svc.add_item(db, ctx.org, ctx.user, model, data)

    @router.get(f"/{path}/{{item_id}}", response_model=body_out, name=f"get_{path}")
    def read_item(item_id: uuid.UUID, db: ScopedDb) -> Any:
        return get_or_404(db, item_id)

    @router.put(f"/{path}/{{item_id}}", response_model=body_out, name=f"update_{path}")
    def update_item(
        item_id: uuid.UUID,
        data: body_in,  # type: ignore[valid-type]
        db: ScopedDb,
        ctx: CurrentAuth,
        storage: Storage,
    ) -> Any:
        item = get_or_404(db, item_id)
        svc.change_item(db, ctx.org, ctx.user, item, data, storage)
        return item

    @router.delete(f"/{path}/{{item_id}}", status_code=204, name=f"delete_{path}")
    def delete_item(
        item_id: uuid.UUID, db: ScopedDb, ctx: CurrentAuth, storage: Storage
    ) -> Response:
        svc.delete_item(db, ctx.org, ctx.user, get_or_404(db, item_id), storage)
        return Response(status_code=204)


# The reading of the knowledge base belongs to « Réponse aux appels d'offres » (lot 3)
REPONSE = Depends(require_module("reponse"))


@router.get("/suggestions", dependencies=[REPONSE])
def get_suggestions(ctx: CurrentAuth, db: ScopedDb) -> SuggestionsOut:
    """US-1.6: the last reading of the documents and the lines it proposes."""
    return prefill.list_suggestions(db, ctx.org)


@router.post("/suggestions/read", status_code=202, dependencies=[REPONSE])
def read_documents(
    ctx: CurrentAuth,
    db: ScopedDb,
    queue: Annotated[JobQueue, Depends(get_job_queue)],
) -> ReadJobOut:
    """US-1.6: read the knowledge base in the background to propose profile lines."""
    job = prefill.request_read(db, ctx.org, queue, ctx.user.id)
    return prefill.job_out(job)


@router.post("/suggestions/accept", dependencies=[REPONSE])
def accept_suggestions(data: AcceptIn, ctx: CurrentAuth, db: ScopedDb) -> AcceptOut:
    """US-1.6: the lines the user checked (and completed) join the profile."""
    return prefill.accept(db, ctx.org, ctx.user.id, data.items)


@router.post("/suggestions/{suggestion_id}/dismiss", status_code=204, dependencies=[REPONSE])
def dismiss_suggestion(suggestion_id: uuid.UUID, db: ScopedDb) -> Response:
    prefill.dismiss(db, suggestion_id)
    return Response(status_code=204)


XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def _means_routes(
    path: str, model: Any, sheet: Any, name_field: str, entity: str, filename: str
) -> None:
    """Excel template and import of a list of means (staff, equipment), like the references.

    Declared before the generic CRUD so "/<path>/template.xlsx" is not read as an item id.
    """

    @router.get(f"/{path}/template.xlsx", name=f"{path}_template")
    def template(_: CurrentAuth) -> Response:
        return Response(
            sheets.build_template(sheet),
            media_type=XLSX,
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )

    # Plain ``def``: parsing and the DB session are blocking (run in the thread pool).
    @router.post(f"/{path}/import", name=f"{path}_import")
    def import_rows(
        file: UploadFile,
        ctx: CurrentAuth,
        db: ScopedDb,
        dry_run: Annotated[bool, Query()] = False,
    ) -> ImportReportOut:
        """Add the new valid lines, skip those already in the profile, report the others."""
        results, ignored = sheets.parse_workbook(file.file.read(sheets.MAX_BYTES + 1), sheet)
        existing = list(db.scalars(select(getattr(model, name_field))))  # this company's only
        rows = means.sort_rows(results, existing, name_field)
        if not dry_run and rows.new:
            for r in rows.new:
                assert r.data is not None
                db.add(model(**r.data.model_dump()))
            svc.audit(
                db,
                ctx.user.id,
                "import",
                entity,
                meta={"created": len(rows.new), "skipped": len(rows.skipped)},
            )
            db.flush()
            svc.refresh_completeness(db, ctx.org)
            db.commit()
        return ImportReportOut(
            dry_run=dry_run,
            total=len(results),
            created=0 if dry_run else len(rows.new),
            errors=[ImportErrorOut(row=r.row, message=r.error or "") for r in rows.errors],
            ignored_columns=ignored,
            skipped=[ImportErrorOut(row=r.row, message=r.error or "") for r in rows.skipped],
        )


_means_routes(
    "human-resources",
    HumanResource,
    means.STAFF,
    "qualification",
    "human_resource",
    "modele-moyens-humains-pilao.xlsx",
)
_means_routes(
    "equipment", Equipment, means.EQUIPMENT, "name", "equipment", "modele-materiel-pilao.xlsx"
)
add_crud("human-resources", HumanResource, HumanResourceIn, HumanResourceOut)
add_crud("equipment", Equipment, EquipmentIn, EquipmentOut)
add_crud("certifications", Certification, CertificationIn, CertificationOut)


# Declared before the generic CRUD so "/references/template.xlsx" is not read as an item id.
@router.get("/references/template.xlsx")
def references_template(_: CurrentAuth) -> Response:
    return Response(
        xl.build_template(),
        media_type=XLSX,
        headers={"Content-Disposition": 'attachment; filename="modele-references-pilao.xlsx"'},
    )


# Plain ``def``: workbook parsing and the DB session are blocking, so FastAPI runs this in
# its thread pool instead of stalling the event loop for every other request.
@router.post("/references/import")
def import_references(
    file: UploadFile,
    ctx: CurrentAuth,
    db: ScopedDb,
    dry_run: Annotated[bool, Query()] = False,
) -> ImportReportOut:
    """Import the valid rows and report the others (``dry_run`` validates without saving)."""
    content = file.file.read(xl.MAX_BYTES + 1)
    results, ignored = xl.parse_workbook(content)
    valid = [r for r in results if r.data is not None]
    if not ctx.user.sees_prices and any(r.data.amount_cents for r in valid if r.data):
        ignored = [*ignored, xl.AMOUNT]  # an account without the prices writes no amount
        for r in valid:
            assert r.data is not None
            r.data.amount_cents = None
    if not dry_run and valid:
        for r in valid:
            assert r.data is not None
            db.add(CompanyReference(**r.data.model_dump()))
        svc.audit(db, ctx.user.id, "import", "company_reference", meta={"created": len(valid)})
        db.flush()
        svc.refresh_completeness(db, ctx.org)
        db.commit()
    return ImportReportOut(
        dry_run=dry_run,
        total=len(results),
        created=0 if dry_run else len(valid),
        errors=[ImportErrorOut(row=r.row, message=r.error or "") for r in results if r.error],
        ignored_columns=ignored,
    )


add_crud("references", CompanyReference, ReferenceIn, ReferenceOut)
add_crud("people", CompanyPerson, PersonIn, PersonOut)
add_crud("products", CompanyProduct, CompanyProductIn, CompanyProductOut)
# the usual promises have their own routes below
add_crud("facts", CompanyFact, FactIn, FactOut, listed=CompanyFact.key.is_(None))


@router.get("/commitments")
def list_commitments(_: CurrentAuth, db: ScopedDb) -> list[CommitmentOut]:
    """The promises most buyers ask, with what the company accepts to keep (ADR-099)."""
    return facts.commitments(db)


@router.put("/commitments/{key}")
def put_commitment(
    key: str, data: CommitmentIn, ctx: CurrentAuth, db: ScopedDb
) -> list[CommitmentOut]:
    return facts.commit_to(db, ctx.user, key, data.value)


CRM = Depends(require_module("crm"))


@router.get("/crm-proposals", dependencies=[CRM])
def crm_proposals(_: CurrentAuth, db: ScopedDb) -> CrmProposalsOut:
    """What the stock, the team, the contracts and the works can give the profile (ADR-099)."""
    return sources.proposals(db)


@router.post("/crm-proposals/accept", dependencies=[CRM])
def accept_proposals(data: SourcesIn, ctx: CurrentAuth, db: ScopedDb) -> CrmProposalsOut:
    return sources.accept(db, ctx.org, ctx.user, data.sources)


@router.post("/crm-proposals/dismiss", dependencies=[CRM])
def dismiss_proposals(data: SourcesIn, ctx: CurrentAuth, db: ScopedDb) -> CrmProposalsOut:
    return sources.dismiss(db, ctx.user, data.sources)


@router.post("/crm-proposals/again", dependencies=[CRM])
def propose_again(_: CurrentAuth, db: ScopedDb) -> CrmProposalsOut:
    return sources.propose_again(db)


@router.get("/headcount")
def get_headcount(ctx: CurrentAuth, db: ScopedDb) -> HeadcountOut:
    """How many people the company employs, the lines that may count someone twice (ADR-107)."""
    return headcount.shown(db, ctx.org)


@router.put("/headcount")
def put_headcount(data: HeadcountIn, ctx: CurrentAuth, db: ScopedDb) -> HeadcountOut:
    return headcount.set_total(db, ctx.org, ctx.user, data.total)


@router.post("/headcount/same")
def same_people(data: SameLinesIn, ctx: CurrentAuth, db: ScopedDb) -> HeadcountOut:
    """« Ce sont les mêmes personnes »: one line stays."""
    return headcount.same_people(db, ctx.org, ctx.user, data.ids)


@router.post("/headcount/apart")
def other_people(data: SameLinesIn, ctx: CurrentAuth, db: ScopedDb) -> HeadcountOut:
    """« Ce sont d'autres personnes »: no longer asked."""
    return headcount.other_people(db, ctx.org, ctx.user, data.ids)


@router.get("/essentials")
def get_essentials(ctx: CurrentAuth, db: ScopedDb) -> EssentialsOut:
    """The 8 pieces of information almost every tender asks, and which are given."""
    return facts.essentials_of(db, ctx.org, paris_today())


@router.put("/essentials")
def put_essentials(data: EssentialsIn, ctx: CurrentAuth, db: ScopedDb) -> EssentialsOut:
    facts.hide_essentials(db, ctx.org, data.hidden)
    return facts.essentials_of(db, ctx.org, paris_today())
