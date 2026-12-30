import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, Response, UploadFile
from sqlalchemy import select

from app.core.deps import CurrentAuth, ScopedDb, require_module
from app.core.errors import ApiError
from app.db.models import (
    Bid,
    DceAnalysis,
    DceFile,
    DcePage,
    DceVersion,
    Memoir,
    Organization,
    Requirement,
    User,
)
from app.domain import framework_amounts, imposed_font
from app.routers.files import Storage, _scanner
from app.schemas.bids import (
    AnalysisChangeOut,
    AnalysisCommentIn,
    AnalysisCommentOut,
    AnalysisOut,
    AnalysisRunIn,
    BidIn,
    BidItemOut,
    BidOut,
    BidPatch,
    BidStatus,
    DceFileOut,
    DceKindIn,
    DcePageOut,
    DceVersionOut,
    DeadlineIn,
    DocumentCheckOut,
    FactorOut,
    FrameworkAmountsOut,
    GoNoGoOut,
    ImposedFontOut,
    LotsOut,
    RequirementOut,
    SourceOut,
)
from app.schemas.past_awards import PastAwardsOut
from app.services import analysis_comments as comments_svc
from app.services import bid_facts
from app.services import bids as svc
from app.services import dce as dce_svc
from app.services import dce_analysis as analysis_svc
from app.services import past_award_searches as searches
from app.services.company_word import comments_of
from app.storage.antivirus import VirusScanner
from app.workers.queue import JobQueue, get_job_queue

router = APIRouter(tags=["bids"], dependencies=[Depends(require_module("reponse"))])
Queue = Annotated[JobQueue, Depends(get_job_queue)]


def _bid(db: ScopedDb, bid_id: uuid.UUID) -> Bid:
    bid = db.get(Bid, bid_id)
    if bid is None:
        raise ApiError(404, "not_found", "Dossier introuvable.")
    return bid


def _version_out(db: ScopedDb, version: DceVersion) -> DceVersionOut:
    files = db.scalars(
        select(DceFile).where(DceFile.dce_version_id == version.id).order_by(DceFile.path)
    )
    out = DceVersionOut.model_validate(version)
    uploader = db.get(User, version.uploaded_by) if version.uploaded_by else None
    return out.model_copy(
        update={
            "files": [DceFileOut.model_validate(f) for f in files],
            "uploaded_by_name": (uploader.full_name or uploader.email) if uploader else None,
            # what was not read, and why (the bookkeeping of the additions stays inside)
            "skipped": [{"path": x["path"], "reason": x["reason"]} for x in version.skipped],
        }
    )


@router.post("/bids", status_code=201)
def create_bid(data: BidIn, ctx: CurrentAuth, db: ScopedDb) -> BidOut:
    return BidOut.model_validate(svc.create_bid(db, ctx.user, data))


@router.get("/bids")
def list_bids(
    db: ScopedDb, status: Annotated[BidStatus | None, Query()] = None
) -> list[BidItemOut]:
    """Every dossier, the archived ones too (the page shows them apart), and where it stands."""
    stmt = select(Bid).order_by(Bid.deadline_at.asc().nulls_last(), Bid.created_at.desc())
    if status is not None:
        stmt = stmt.where(Bid.status == status)
    return svc.list_items(db, db.scalars(stmt).all())


def _bid_out(db: ScopedDb, bid: Bid, sees_prices: bool) -> BidOut:
    """The dossier with its progress (the marks of its tabs) and what to say of its date."""
    progress = svc.progress(db, bid, sees_prices)
    more = {"progress": progress, "deadline": bid_facts.deadline_note(db, bid)}
    return BidOut.model_validate(bid).model_copy(update=more)


@router.get("/bids/{bid_id}")
def get_bid(bid_id: uuid.UUID, ctx: CurrentAuth, db: ScopedDb) -> BidOut:
    return _bid_out(db, _bid(db, bid_id), ctx.user.can_see_prices)


@router.patch("/bids/{bid_id}")
def patch_bid(bid_id: uuid.UUID, data: BidPatch, ctx: CurrentAuth, db: ScopedDb) -> BidOut:
    bid = svc.update_bid(db, ctx.user, _bid(db, bid_id), data)
    return _bid_out(db, bid, ctx.user.can_see_prices)


@router.post("/bids/{bid_id}/past-awards")
def past_awards(
    bid_id: uuid.UUID, db: ScopedDb, queue: Queue, again: bool = False
) -> PastAwardsOut:
    """US-2.6: who won the contract before (ADR-096). The page asks until it is ready."""
    return searches.for_bid(db, _bid(db, bid_id), queue, again)


@router.post("/bids/{bid_id}/deadline")
def take_deadline(bid_id: uuid.UUID, data: DeadlineIn, ctx: CurrentAuth, db: ScopedDb) -> BidOut:
    """The date of the DCE, the former one, or the one the dossier has: the user's choice."""
    bid = bid_facts.take_deadline(db, ctx.user, _bid(db, bid_id), data.take)
    return _bid_out(db, bid, ctx.user.can_see_prices)


@router.post("/bids/{bid_id}/archive")
def archive_bid(bid_id: uuid.UUID, ctx: CurrentAuth, db: ScopedDb) -> BidOut:
    """Put aside: out of the work of the day, everything kept (ADR-102)."""
    return BidOut.model_validate(svc.set_archived(db, ctx.user, _bid(db, bid_id), True))


@router.post("/bids/{bid_id}/restore")
def restore_bid(bid_id: uuid.UUID, ctx: CurrentAuth, db: ScopedDb) -> BidOut:
    return BidOut.model_validate(svc.set_archived(db, ctx.user, _bid(db, bid_id), False))


@router.delete("/bids/{bid_id}", status_code=204)
def delete_bid(bid_id: uuid.UUID, ctx: CurrentAuth, db: ScopedDb, storage: Storage) -> Response:
    svc.delete_bid(db, ctx.user, _bid(db, bid_id), storage)
    return Response(status_code=204)


@router.post("/bids/{bid_id}/dce", status_code=202)
def deposit_dce(
    bid_id: uuid.UUID,
    files: list[UploadFile],
    ctx: CurrentAuth,
    db: ScopedDb,
    storage: Storage,
    scanner: Annotated[VirusScanner, Depends(_scanner)],
    queue: Queue,
    mode: Literal["new", "add"] = "new",
    analyse: bool = True,
) -> DceVersionOut:
    """Deposit the DCE (ZIP and/or documents), processed in the background: poll
    ``GET /bids/{id}/dce`` for its status and its files. ``mode=new``: a new version (the buyer
    published one); ``mode=add``: forgotten pieces added to the current version. ``analyse``
    false: the analysis waits for « Lancer l'analyse »."""
    uploads = [(f.file, f.filename) for f in files]
    bid = _bid(db, bid_id)
    if mode == "add":
        version = dce_svc.add_files(db, ctx.org, ctx.user, bid, uploads, storage, scanner, queue)
    else:
        version = dce_svc.create_version(
            db, ctx.org, ctx.user, bid, uploads, storage, scanner, queue, auto_analysis=analyse
        )
    return _version_out(db, version)


@router.get("/bids/{bid_id}/dce")
def list_versions(bid_id: uuid.UUID, db: ScopedDb) -> list[DceVersionOut]:
    bid = _bid(db, bid_id)
    versions = db.scalars(
        select(DceVersion).where(DceVersion.bid_id == bid.id).order_by(DceVersion.version.desc())
    )
    return [_version_out(db, v) for v in versions]


@router.get("/bids/{bid_id}/dce/{version}")
def get_version(bid_id: uuid.UUID, version: int, db: ScopedDb) -> DceVersionOut:
    bid = _bid(db, bid_id)
    row = db.scalar(
        select(DceVersion).where(DceVersion.bid_id == bid.id, DceVersion.version == version)
    )
    if row is None:
        raise ApiError(404, "not_found", "Version introuvable.")
    return _version_out(db, row)


@router.patch("/dce-files/{file_id}")
def set_kind(file_id: uuid.UUID, data: DceKindIn, db: ScopedDb) -> DceFileOut:
    """The user corrects the automatic typing (US-3.1 CA2)."""
    row = db.get(DceFile, file_id)
    if row is None:
        raise ApiError(404, "not_found", "Fichier introuvable.")
    dce_svc.set_kind(db, row, data.kind)
    return DceFileOut.model_validate(row)


@router.get("/dce-files/{file_id}/pages")
def get_pages(
    file_id: uuid.UUID,
    db: ScopedDb,
    first: Annotated[int, Query(alias="from", ge=1)] = 1,
    count: Annotated[int, Query(ge=1, le=50)] = 20,
) -> list[DcePageOut]:
    """Page texts of a DCE piece, used to show the source of an extracted fact."""
    row = db.get(DceFile, file_id)
    if row is None:
        raise ApiError(404, "not_found", "Fichier introuvable.")
    pages = db.scalars(
        select(DcePage)
        .where(DcePage.dce_file_id == row.id, DcePage.page >= first)
        .order_by(DcePage.page)
        .limit(count)
    )
    return [DcePageOut.model_validate(p) for p in pages]


@router.post("/bids/{bid_id}/analysis", status_code=202)
def run_analysis(
    bid_id: uuid.UUID,
    ctx: CurrentAuth,
    db: ScopedDb,
    queue: Queue,
    data: AnalysisRunIn | None = None,
) -> AnalysisOut:
    """Re-run the AI analysis on the latest ready DCE version (paid in credits, lot 4), with the
    comments of the company and the one given here (ADR-068)."""
    bid = _bid(db, bid_id)
    comment = data.comment if data is not None else None
    analysis = comments_svc.relaunch(db, ctx.user, bid, comment, queue)
    return _analysis_out(db, analysis)


@router.post("/bids/{bid_id}/analysis/comments", status_code=202)
def comment_analysis(
    bid_id: uuid.UUID, data: AnalysisCommentIn, ctx: CurrentAuth, db: ScopedDb, queue: Queue
) -> AnalysisOut:
    """A comment on one point: the AI reads the DCE again for it (ADR-068, paid in credits), or
    the next analysis does (``later``, free, ADR-074)."""
    bid = _bid(db, bid_id)
    comments_svc.ask(db, ctx.user, bid, data, queue)
    return _latest_analysis(db, bid)


@router.post("/bids/{bid_id}/analysis/comments/{comment_id}/validate", status_code=202)
def validate_comment(
    bid_id: uuid.UUID, comment_id: uuid.UUID, ctx: CurrentAuth, db: ScopedDb, queue: Queue
) -> AnalysisOut:
    """« Valider » a note: its point is read again now (paid in credits, ADR-077)."""
    bid = _bid(db, bid_id)
    comments_svc.validate(db, ctx.user, bid, comment_id, queue)
    return _latest_analysis(db, bid)


@router.post("/bids/{bid_id}/analysis/comments/{comment_id}/keep")
def keep_comment(
    bid_id: uuid.UUID, comment_id: uuid.UUID, ctx: CurrentAuth, db: ScopedDb
) -> AnalysisOut:
    """« Garder ma version », against what the DCE says."""
    bid = _bid(db, bid_id)
    comments_svc.keep(db, ctx.user, bid, comment_id)
    return _latest_analysis(db, bid)


@router.delete("/bids/{bid_id}/analysis/comments/{comment_id}")
def remove_comment(
    bid_id: uuid.UUID, comment_id: uuid.UUID, ctx: CurrentAuth, db: ScopedDb
) -> AnalysisOut:
    """« Annuler »: the point as before its correction, the comment forgotten."""
    bid = _bid(db, bid_id)
    comments_svc.remove(db, ctx.user, bid, comment_id)
    return _latest_analysis(db, bid)


@router.get("/bids/{bid_id}/analysis")
def get_analysis(bid_id: uuid.UUID, db: ScopedDb) -> AnalysisOut:
    """Latest analysis sheet. Every item carries its source: file, page, dce_file_id."""
    return _latest_analysis(db, _bid(db, bid_id))


def _latest_analysis(db: ScopedDb, bid: Bid) -> AnalysisOut:
    analysis = db.scalars(
        select(DceAnalysis)
        .where(DceAnalysis.bid_id == bid.id)
        .order_by(DceAnalysis.created_at.desc())
    ).first()
    if analysis is None:
        raise ApiError(404, "not_found", "Aucune analyse pour ce dossier.")
    return _analysis_out(db, analysis)


def _source_out(source: object) -> SourceOut | None:
    """A source stored in the analysis JSON, when it still names its DCE file."""
    if not isinstance(source, dict):
        return None
    try:
        return SourceOut.model_validate(source)
    except ValueError:
        return None


def _analysis_out(db: ScopedDb, analysis: DceAnalysis) -> AnalysisOut:
    version = db.get_one(DceVersion, analysis.dce_version_id)
    files = {
        f.id: f.path
        for f in db.scalars(select(DceFile).where(DceFile.dce_version_id == version.id))
    }
    requirements = [
        RequirementOut(
            id=r.id,
            ref=r.ref,
            text=r.text,
            category=r.category,
            importance=r.importance,
            source=(
                SourceOut(file=files[r.source_file_id], page=r.page, dce_file_id=r.source_file_id)
                if r.source_file_id in files
                else None
            ),
        )
        for r in db.scalars(
            select(Requirement)
            .where(Requirement.dce_analysis_id == analysis.id)
            .order_by(Requirement.position)
        )
    ]
    documents: list[DocumentCheckOut] = []
    go_no_go: GoNoGoOut | None = None
    lots: LotsOut | None = None
    framework: FrameworkAmountsOut | None = None
    font: ImposedFontOut | None = None
    if analysis.status == "ready" and analysis.data is not None:
        if (imposed := imposed_font.from_analysis(analysis.data)) is not None:
            font = ImposedFontOut(name=imposed.name, size=imposed.size)
        fa = framework_amounts.from_analysis(analysis.data)
        if fa is not None:
            framework = FrameworkAmountsOut(
                minimum_eur_ht=fa.minimum_cents / 100 if fa.minimum_cents is not None else None,
                maximum_eur_ht=fa.maximum_cents / 100 if fa.maximum_cents is not None else None,
                per_year=fa.per_year,
                label=framework_amounts.describe(fa, standalone=True),
                source=_source_out(fa.source),
            )
        bid = db.get_one(Bid, analysis.bid_id)
        org = db.get_one(Organization, analysis.org_id)
        checks, opinion = analysis_svc.review(db, org, bid, analysis.data)
        documents = [DocumentCheckOut(**vars(c)) for c in checks]
        lots = analysis_svc.lots_out(db, bid, analysis.data)
        if opinion is not None:
            go_no_go = GoNoGoOut(
                score=opinion.score,
                verdict=opinion.verdict,
                factors=[FactorOut(**vars(f)) for f in opinion.factors],
                disclaimer=opinion.disclaimer,
            )
    return AnalysisOut(
        documents=documents,
        go_no_go=go_no_go,
        lots=lots,
        framework_amounts=framework,
        imposed_font=font,
        id=analysis.id,
        status=analysis.status,
        error=analysis.error,
        dce_version=version.version,
        data=analysis.data,
        requirements=requirements,
        warnings=analysis.warnings,
        model=analysis.model,
        prompt_version=analysis.prompt_version,
        created_at=analysis.created_at,
        comments=_comments_out(db, analysis),
        changes=[
            AnalysisChangeOut(
                kind=x.kind,
                label=x.label,
                before=x.before,
                after=x.after,
                source=_source_out(x.source),
            )
            for x in analysis_svc.changes(db, analysis) or []
        ],
        memoir_started=db.scalar(
            select(Memoir.id).where(Memoir.bid_id == analysis.bid_id, Memoir.status != "draft")
        )
        is not None,
    )


def _comments_out(db: ScopedDb, analysis: DceAnalysis) -> list[AnalysisCommentOut]:
    comments = comments_of(db, analysis.bid_id)
    ids = {c.created_by for c in comments if c.created_by is not None}
    people = {
        u.id: u.full_name or u.email for u in db.scalars(select(User).where(User.id.in_(ids)))
    }
    ready = analysis.status == "ready"
    out = []
    for c in comments:
        here = ready and c.dce_analysis_id == analysis.id
        out.append(
            AnalysisCommentOut(
                id=c.id,
                point=c.point,
                item=c.item,
                shown_item=comments_svc.shown_item(c, analysis.id),
                label=c.label,
                text=c.text,
                author=people.get(c.created_by) if c.created_by else None,
                created_at=c.created_at,
                status=c.status,
                error=c.error,
                verdict=c.verdict,
                answer=c.answer,
                source=_source_out(c.source),
                set_aside=c.set_aside,
                wider=c.wider,
                undoable=here and c.change is not None,
                can_keep=here and c.verdict == "kept",
                can_validate=ready and comments_svc.can_validate(c, analysis),
                waiting=ready and comments_svc.waiting(c, analysis),
                follow_up=c.follow_up,
            )
        )
    return out
