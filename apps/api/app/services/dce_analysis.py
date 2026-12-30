"""AI analysis of a DCE version (US-3.2) with verified sources (CLAUDE.md §5.2)."""

import logging
import uuid
from collections.abc import Collection
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from functools import partial
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai import llm
from app.ai.prompts import load_prompt
from app.core.config import get_settings
from app.core.errors import ApiError
from app.core.tenancy import scope_session
from app.db.models import (
    Bid,
    CompanyProfile,
    ComplianceDocument,
    DceAnalysis,
    DceFile,
    DcePage,
    DceVersion,
    Job,
    Organization,
    Requirement,
)
from app.domain import framework_amounts
from app.domain import go_no_go as gng
from app.domain import vault as vault_rules
from app.domain.analysis_diff import Change, compare, told
from app.domain.dce import PRICE_KINDS, amends, normalize
from app.domain.deadlines import parse_datetime
from app.domain.lots import Lot
from app.domain.trades import TRADES
from app.schemas.bids import LotOut, LotsOut
from app.schemas.dce_analysis import CommentAnswer, DceAnalysisData, DceExtraction, Source
from app.services import bid_facts, bid_lots, comment_carry, company_word, credits
from app.services import vault as vault_svc
from app.services.assistant import follow
from app.services.jobs import set_job_status
from app.workers.queue import ANALYSIS_JOB_TIMEOUT_SECONDS, JobQueue

logger = logging.getLogger("pilao.dce_analysis")
JOB_KIND = "analyze_dce"
# Past two timeouts without a sign of life (each attempt and each retry touches the analysis),
# the work is dead: a relaunch closes it, the sweep closes it if nobody relaunches.
STALE_AFTER = timedelta(seconds=2 * ANALYSIS_JOB_TIMEOUT_SECONDS)
INTERRUPTED = "L'analyse s'est interrompue. Relancez-la."
TASK = "dce_extraction"
PROMPT = "extraction_dce"
MAX_OUTPUT_TOKENS = 16_000
# Order in which pieces are given to the model when everything does not fit.
PRIORITY = {"rc": 0, "ccap": 1, "ae": 2, "annex": 3, "other": 4, "cctp": 5}
SCHEMA_PATH = Path(get_settings().prompts_dir).parent / "schemas" / "dce_analysis.schema.json"

SCOPE_FULL = "produis la fiche complète, toutes rubriques comprises."
SCOPE_NO_REQUIREMENTS = (
    "remplis toutes les rubriques SAUF `requirements`, que tu laisses vide (le CCTP est "
    "analysé séparément)."
)
SCOPE_REQUIREMENTS = (
    "ne remplis QUE `requirements` à partir de cet extrait du CCTP ({pages}), et "
    "`comment_answers` pour les commentaires que cet extrait éclaire ; laisse les autres "
    "rubriques vides ou nulles."
)
_GENERAL_SCOPES = (SCOPE_FULL, SCOPE_NO_REQUIREMENTS)


# ---------- documents sent to the model ---------------------------------------------------


@dataclass
class Doc:
    dce_file_id: uuid.UUID
    name: str
    kind: str
    paginated: bool
    pages: list[tuple[int, str]] = field(default_factory=list)

    @property
    def size(self) -> int:
        return sum(len(t) for _, t in self.pages)

    @property
    def amends(self) -> bool:
        """It changes the other pieces: a postponement letter, a corrective notice."""
        return amends(self.name, "\n".join(t for _, t in self.pages))


def _neutralize(text: str) -> str:
    """A document must not be able to close its own <document> tag (prompt injection)."""
    return text.replace("<document", "‹document").replace("</document", "‹/document")


def render(doc: Doc, pages: list[tuple[int, str]] | None = None) -> str:
    body = []
    for number, text in pages if pages is not None else doc.pages:
        body.append(
            f"[[PAGE {number}]]\n{_neutralize(text)}" if doc.paginated else _neutralize(text)
        )
    name = doc.name.replace('"', "'")
    return f'<document name="{name}" kind="{doc.kind}">\n' + "\n".join(body) + "\n</document>"


def load_docs(db: Session, version: DceVersion) -> tuple[list[Doc], list[str]]:
    warnings: list[str] = []
    docs: list[Doc] = []
    files = db.scalars(
        select(DceFile).where(DceFile.dce_version_id == version.id).order_by(DceFile.path)
    )
    for f in files:
        if f.detected_kind in PRICE_KINDS:
            warnings.append(
                f"« {f.path} » ({f.detected_kind.upper()}) : à chiffrer dans l'onglet Prix."
            )
            continue
        if f.text_status == "ocr_unavailable":
            warnings.append(
                f"« {f.path} » est scanné et n'a pas pu être lu : son contenu manque à l'analyse."
            )
        pages = db.execute(
            select(DcePage.page, DcePage.text)
            .where(DcePage.dce_file_id == f.id)
            .order_by(DcePage.page)
        ).all()
        doc = Doc(
            f.id, f.path, f.detected_kind, f.paginated, [(p, t) for p, t in pages if t.strip()]
        )
        if doc.pages:
            docs.append(doc)
    order = {d.name: 0 if d.amends else 1 + PRIORITY.get(d.kind, 4) for d in docs}
    docs.sort(key=lambda d: (order[d.name], d.name))
    return docs, warnings


@dataclass(frozen=True)
class Call:
    scope: str
    documents: str
    sent: frozenset[tuple[str, int]] = frozenset()  # (file name, page) given to the model


def _sent(doc: Doc, pages: list[tuple[int, str]] | None = None) -> set[tuple[str, int]]:
    return {(doc.name, p) for p, _ in (pages if pages is not None else doc.pages)}


def _pages(doc: Doc, wanted: Collection[tuple[str, int]]) -> list[tuple[int, str]]:
    return [(p, t) for p, t in doc.pages if (doc.name, p) in wanted]


def plan_calls(
    docs: list[Doc],
    budget: int,
    max_calls: int,
    near: Collection[tuple[str, int]] = (),
) -> tuple[list[Call], list[str]]:
    """One call if everything fits; otherwise the RC/CCAP/annexes, then the CCTP in slices.

    ``near``: the (file, page) pairs the company's comments speak of. When the DCE is too long
    they are read whatever is left out (ADR-074)."""
    warnings: list[str] = []
    if sum(d.size for d in docs) <= budget:
        everything = frozenset(pair for d in docs for pair in _sent(d))
        return [Call(SCOPE_FULL, "\n\n".join(render(d) for d in docs), everything)], warnings

    others = [d for d in docs if d.kind != "cctp"]
    cctps = [d for d in docs if d.kind == "cctp"]
    parts, used, full = [], 0, False
    sent: set[tuple[str, int]] = set()
    for n, doc in enumerate(others):
        # what the comments speak of in the next documents keeps its room
        owed = sum(len(t) for later in others[n + 1 :] for _, t in _pages(later, near))
        room = budget - used - owed
        if doc.size <= room and not full:
            parts.append(render(doc))
            sent |= _sent(doc)
            used += doc.size
            continue
        kept, first = {}, 0
        for number, text in _pages(doc, near):
            if len(text) <= room:
                kept[number] = text
                room -= len(text)
        for number, text in doc.pages if not full else []:
            if number in kept:
                continue
            if len(text) > room:
                break
            kept[number] = text
            room -= len(text)
            first += 1
        full = True  # the documents after it only give the pages of the comments
        if kept:
            pages = sorted(kept.items())
            parts.append(render(doc, pages))
            sent |= _sent(doc, pages)
            used += sum(len(t) for _, t in pages)
            warnings.append(
                f"« {doc.name} » est trop long : seules ses premières pages ont été analysées."
                if first
                else f"« {doc.name} » : seules les pages de vos commentaires ont été analysées,"
                " le DCE est trop volumineux."
            )
        else:
            warnings.append(f"« {doc.name} » n'a pas pu être analysé : DCE trop volumineux.")
    calls = (
        [
            Call(
                SCOPE_NO_REQUIREMENTS if cctps else SCOPE_FULL,
                "\n\n".join(parts),
                frozenset(sent),
            )
        ]
        if parts
        else []  # only an oversized CCTP: no empty call for the other rubrics
    )
    general = len(calls)

    for doc in cctps:
        window: list[tuple[int, str]] = []
        size = 0
        for number, text in doc.pages:
            if window and size + len(text) > budget:
                calls.append(_cctp_call(doc, window))
                window, size = [], 0
            window.append((number, text[:budget]))
            size += min(len(text), budget)
        if window:
            calls.append(_cctp_call(doc, window))
    if len(calls) > max_calls:
        room, slices = max_calls - general, calls[general:]
        wanted = set(near)
        order = sorted(range(len(slices)), key=lambda i: (not (slices[i].sent & wanted), i))
        chosen = sorted(order[:room])
        warnings.append(
            f"DCE très volumineux : seules les {room} premières tranches du CCTP ont été analysées."
            if chosen == list(range(room))
            else f"DCE très volumineux : {room} tranches du CCTP sur {len(slices)} ont été"
            " analysées, dont celles de vos commentaires."
        )
        calls = calls[:general] + [slices[i] for i in chosen]
    return calls, warnings


def _cctp_call(doc: Doc, window: list[tuple[int, str]]) -> Call:
    pages = f"pages {window[0][0]} à {window[-1][0]}" if doc.paginated else "document entier"
    return Call(
        SCOPE_REQUIREMENTS.format(pages=pages), render(doc, window), frozenset(_sent(doc, window))
    )


# ---------- source verification -----------------------------------------------------------


class Sources:
    def __init__(self, docs: list[Doc], sent: set[tuple[str, int]] | None = None) -> None:
        self.sent = sent
        self.by_name = {d.name: d for d in docs}
        self.by_base: dict[str, Doc | None] = {}
        for d in docs:
            base = d.name.rsplit("/", 1)[-1]
            self.by_base[base] = None if base in self.by_base else d  # ambiguous -> None

    def resolve(self, source: Source | None) -> dict[str, Any] | None:
        """The verified source as stored ({file, page, dce_file_id}), or None if unverifiable."""
        if source is None:
            return None
        doc = self.by_name.get(source.file) or self.by_base.get(source.file.rsplit("/", 1)[-1])
        if doc is None:
            return None
        pages = {p for p, _ in doc.pages}
        if self.sent is not None:  # only what the model actually received can be cited
            pages = {p for name, p in self.sent if name == doc.name}
            if not doc.paginated and not pages:
                return None
        if doc.paginated:
            if source.page is None or source.page not in pages:
                return None
        elif source.page not in (None, 1):
            return None
        return {
            "file": doc.name,
            "page": source.page if doc.paginated else None,
            "dce_file_id": str(doc.dce_file_id),
        }


def verify(
    data: DceAnalysisData,
    docs: list[Doc],
    sent: set[tuple[str, int]] | None = None,
    *,
    on_word: bool = False,
) -> tuple[dict[str, Any], list[str]]:
    """Keep only what carries a verifiable source; say what was dropped.

    ``sent`` restricts sources to the (file, page) pairs really given to the model.
    ``on_word``: a point the company states itself (ADR-068) is kept without a page.
    """
    src = Sources(docs, sent)
    warnings: list[str] = []
    out: dict[str, Any] = data.model_dump(mode="json", exclude={"comment_answers"})

    def sourced_field(container: dict[str, Any], key: str, label: str, obj: Any) -> None:
        if obj is None or obj.value in (None, ""):
            container[key] = None
            return
        verified = src.resolve(obj.source)
        if verified is None and not on_word:
            container[key] = None
            warnings.append(f"{label} : valeur écartée faute de source vérifiable.")
        else:
            container[key] = {"value": obj.value, "source": verified}

    key_info = out["key_info"]
    for key, label in (
        ("buyer_name", "Acheteur"),
        ("title", "Objet"),
        ("procedure", "Procédure"),
        ("estimated_amount_eur_ht", "Montant estimé"),
        ("duration", "Durée"),
        ("submission_deadline", "Date limite de remise"),
        ("submission_platform", "Plateforme de dépôt"),
    ):
        sourced_field(key_info, key, label, getattr(data.key_info, key))
    sourced_field(out, "questions_deadline", "Date limite des questions", data.questions_deadline)
    fa = data.key_info.framework_amounts
    if fa is None or (fa.minimum_eur_ht is None and fa.maximum_eur_ht is None):
        key_info["framework_amounts"] = None
    elif (verified_fa := src.resolve(fa.source)) is None and not on_word:
        key_info["framework_amounts"] = None
        warnings.append("Montants de l'accord-cadre : écartés faute de source vérifiable.")
    else:
        key_info["framework_amounts"]["source"] = verified_fa

    def sourced_list(
        key: str, items: list[Any], label: str, container: dict[str, Any] | None = None
    ) -> None:
        target = container if container is not None else out
        kept = []
        for item, raw in zip(items, target[key], strict=True):
            verified = src.resolve(item.source)
            if verified is None and not on_word:
                warnings.append(
                    f"{label} écarté(e) faute de source vérifiable : « {_short(raw)} »."
                )
                continue
            raw["source"] = verified
            kept.append(raw)
        target[key] = kept

    sourced_list("lots", data.key_info.lots, "Lot", key_info)
    sourced_list("award_criteria", data.award_criteria, "Critère")
    sourced_list("required_documents", data.required_documents, "Pièce demandée")
    sourced_list("requirements", data.requirements, "Exigence")
    sourced_list("watch_points", data.watch_points, "Point de vigilance")

    visit, sv = out["site_visit"], data.site_visit
    if sv.mandatory is not None or sv.dates or sv.details:
        verified = src.resolve(sv.source)
        if verified is None and not on_word:
            out["site_visit"] = {"mandatory": None, "dates": [], "details": None, "source": None}
            warnings.append("Visite : information écartée faute de source vérifiable.")
        else:
            visit["source"] = verified
    else:
        visit["source"] = None  # nothing to cite: never keep an unverified source

    memoir, mr = out["memoir_requirements"], data.memoir_requirements
    if (
        mr.imposed_outline
        or mr.max_pages
        or mr.format_constraints
        or mr.response_template_provided is not None
    ):
        verified = src.resolve(mr.source)
        if verified is None and not on_word:
            # The imposed outline drives the whole memoir (CLAUDE.md §5.4): never trust it unsourced.
            out["memoir_requirements"] = {
                "imposed_outline": [],
                "response_template_provided": None,
                "max_pages": None,
                "format_constraints": None,
                "source": None,
            }
            warnings.append(
                "Plan imposé / nombre de pages : écartés faute de source vérifiable, à vérifier dans le RC."
            )
        else:
            memoir["source"] = verified
    else:
        memoir["source"] = None

    for i, req in enumerate(out["requirements"], start=1):  # stable, gap-free numbering
        req["ref"] = f"CCTP-{i}"
    return out, warnings


def comment_answers(
    results: list[DceExtraction], sources: Sources, numbers: dict[str, uuid.UUID]
) -> dict[uuid.UUID, comment_carry.Answer]:
    """One answer per comment, over the parts of a long DCE: the part that found it wins. The
    DCE is never said to contradict the company without its page."""
    given: dict[uuid.UUID, list[CommentAnswer]] = {}
    for result in results:
        for answer in result.comment_answers:
            if (comment_id := numbers.get(answer.ref.strip())) is not None:
                given.setdefault(comment_id, []).append(answer)
    out = {}
    for comment_id, all_of_them in given.items():
        checked = [(a, sources.resolve(a.source)) for a in all_of_them]
        ranked = sorted(
            checked,
            key=lambda pair: (
                pair[0].status != "replaced",  # it says so of the comments, not of its part
                pair[0].status != "applied",
                pair[0].status != "contradicted" or pair[1] is None,
            ),
        )
        best, source = ranked[0]
        unproved = best.status == "contradicted" and source is None
        out[comment_id] = comment_carry.Answer(
            status="not_found" if unproved else best.status,
            text=comment_carry.NOT_PROVED if unproved else best.answer.strip()[:1000],
            item=next((a.item for a, _ in ranked if a.item), None),
            source=source,
        )
    return out


def _short(raw: dict[str, Any]) -> str:
    text = str(raw.get("text") or raw.get("name") or raw.get("title") or "")
    return text[:80] + ("…" if len(text) > 80 else "")


# ---------- orchestration -----------------------------------------------------------------


WAITING_CREDITS = "Analyse non lancée : crédits insuffisants."


def request_analysis(
    db: Session,
    version: DceVersion,
    queue: JobQueue,
    *,
    user_id: uuid.UUID | None,
    automatic: bool,
) -> DceAnalysis:
    """Start the analysis of ``version`` and take its credits (lot 4). Without enough credits,
    the analysis that starts by itself at the deposit waits (``waiting_credits``) and one asked
    by the user is refused (402)."""
    analysis = DceAnalysis(
        id=uuid.uuid4(),
        bid_id=version.bid_id,
        dce_version_id=version.id,
        status="pending",
        org_id=version.org_id,
    )
    db.add(analysis)
    job = Job(kind=JOB_KIND, ref_id=analysis.id, org_id=version.org_id, status="pending")
    db.add(job)
    db.flush()  # the charge comes after the work exists: a failure gives back this charge only
    try:
        credits.charge(
            db,
            db.get_one(Organization, version.org_id),
            "dce_analysis",
            user_id=user_id,
            bid_id=version.bid_id,
            ref_id=analysis.id,
        )
    except ApiError as exc:
        if not automatic or exc.code != "credits_exhausted":
            raise
        db.delete(job)
        analysis.status, analysis.error = "waiting_credits", WAITING_CREDITS
        db.commit()
        return analysis
    db.commit()
    try:
        queue.enqueue_analyze_dce(analysis.id)
    except Exception:
        logger.exception("could not enqueue analysis %s", analysis.id)
        analysis.status, analysis.error = (
            "error",
            "File d'attente indisponible. Relancez l'analyse.",
        )
        set_job_status(db, JOB_KIND, analysis.id, "error", analysis.error)
        db.commit()
    return analysis


def close_stale(db: Session, analysis: DceAnalysis) -> None:
    """An analysis left for dead (worker killed, timeout, every retry spent): shown as failed,
    its credits given back (lot 4). Caller commits."""
    analysis.status, analysis.error = "error", INTERRUPTED
    set_job_status(db, JOB_KIND, analysis.id, "error", INTERRUPTED)
    _tell(db, analysis)


def changes(db: Session, analysis: DceAnalysis) -> list[Change] | None:
    """What this analysis says that the one before did not; None when it is the first."""
    if analysis.status != "ready" or analysis.data is None:
        return None
    before = db.scalars(
        select(DceAnalysis)
        .where(
            DceAnalysis.bid_id == analysis.bid_id,
            DceAnalysis.status == "ready",
            DceAnalysis.created_at < analysis.created_at,
        )
        .order_by(DceAnalysis.created_at.desc())
    ).first()
    if before is None or before.data is None:
        return None
    return compare(before.data, analysis.data)


def _tell(db: Session, analysis: DceAnalysis) -> None:
    """The end of the analysis, in the conversation that asked for it (ADR-077)."""
    title = f"« {db.get_one(Bid, analysis.bid_id).title} »"
    if analysis.status == "error":
        text = f"L'analyse de {title} n'a pas abouti, vos crédits sont rendus. {analysis.error}"
    else:
        found = changes(db, analysis)
        text = f"L'analyse de {title} est prête."
        if found is not None:
            text += f" {told(found)}"
    follow.tell(db, analysis.id, text)


def rerun(db: Session, bid: Bid, queue: JobQueue, user_id: uuid.UUID) -> DceAnalysis:
    if bid.kind == "consultation":
        raise ApiError(
            422, "not_for_consultation", "Une consultation ne s'analyse pas : chiffrez-la."
        )
    credits.lock_org(db, bid.org_id)  # a second click waits here, then finds the first one
    busy = select(DceAnalysis).where(
        DceAnalysis.bid_id == bid.id, DceAnalysis.status.in_(("pending", "processing"))
    )
    cutoff = datetime.now(UTC) - STALE_AFTER
    for dead in db.scalars(busy.where(DceAnalysis.updated_at <= cutoff)).all():
        close_stale(db, dead)  # its credits come back before the new analysis is paid
    running = db.scalar(
        busy.with_only_columns(DceAnalysis.id).where(DceAnalysis.updated_at > cutoff)
    )
    if running is not None:
        raise ApiError(409, "analysis_running", "Une analyse est déjà en cours.")
    version = db.scalars(
        select(DceVersion)
        .where(DceVersion.bid_id == bid.id, DceVersion.status == "ready")
        .order_by(DceVersion.version.desc())
    ).first()
    if version is None:
        raise ApiError(
            409, "no_dce", "Déposez d'abord un DCE (et attendez la fin de son traitement)."
        )
    return request_analysis(db, version, queue, user_id=user_id, automatic=False)


def company_summary(db: Session, org: Organization) -> str:
    profile = db.scalar(select(CompanyProfile))
    trades = [TRADES[t].label for t in (profile.trades if profile else []) if t in TRADES]
    departments = (
        ", ".join(profile.departments) if profile and profile.departments else "non précisés"
    )
    return f"{org.name} — métiers : {', '.join(trades) or 'non précisés'} — départements : {departments}"


def run_analyze_dce(db: Session, analysis_id: uuid.UUID) -> None:
    analysis = db.get(DceAnalysis, analysis_id)
    if analysis is None or analysis.status not in ("pending", "processing"):
        return  # closed for dead (and refunded) or waiting for credits: never run it
    scope_session(db, analysis.org_id)
    org = db.get_one(Organization, analysis.org_id)
    version = db.get_one(DceVersion, analysis.dce_version_id)
    analysis.status, analysis.error = "processing", None
    set_job_status(db, JOB_KIND, analysis_id, "running")
    db.commit()

    s = get_settings()
    docs, warnings = load_docs(db, version)
    try:
        if not docs:
            raise llm.LlmError("Aucun texte exploitable dans ce DCE.")
        said = company_word.said(db, analysis.bid_id)  # ADR-068, ADR-074
        calls, plan_warnings = plan_calls(
            docs, s.dce_analysis_max_chars, s.dce_analysis_max_calls, said.pages
        )
        warnings += plan_warnings
        if not calls:
            raise llm.LlmError("DCE trop volumineux : aucune pièce n'a pu être analysée.")
        prompt = load_prompt(PROMPT)
        schema = SCHEMA_PATH.read_text(encoding="utf-8")
        company = company_summary(db, org)

        def read(call: Call) -> llm.LlmResult[DceExtraction]:
            system, user = prompt.render(
                company_summary=company,
                documents=call.documents,
                scope=call.scope,
                company_comments=said.text,
                json_schema=schema,
            )
            return llm.complete(
                db,
                org_id=org_id,
                task=TASK,
                bid_id=bid_id,
                messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
                response_model=DceExtraction,
                prompt_version=prompt.version,
                max_tokens=MAX_OUTPUT_TOKENS,
            )

        org_id, bid_id = org.id, analysis.bid_id
        answered = llm.together([partial(read, call) for call in calls])
        results, model = [r.data for r in answered], answered[-1].model
    except llm.LlmProviderError:
        _fail(
            db,
            analysis_id,
            "Service d'IA indisponible, nouvelle tentative en cours.",
            retrying=True,
        )
        raise  # transient: RQ retries
    except llm.LlmError as exc:  # not configured, budget, invalid output, no text: permanent
        _fail(db, analysis_id, str(exc))
        return

    general = [r for c, r in zip(calls, results, strict=True) if c.scope in _GENERAL_SCOPES]
    slices = [r for c, r in zip(calls, results, strict=True) if c.scope not in _GENERAL_SCOPES]
    merged = general[0] if general else DceExtraction()
    if slices:
        merged.requirements = [r for res in slices for r in res.requirements]
    sent = set().union(*(c.sent for c in calls))
    data, source_warnings = verify(merged, docs, sent)
    warnings += source_warnings

    fresh = db.get(DceAnalysis, analysis_id, populate_existing=True)
    if fresh is None:  # bid deleted meanwhile
        db.commit()
        return
    answers = comment_answers(results, Sources(docs, sent), said.numbers)
    data = comment_carry.carry(db, fresh, data, docs, answers)  # what the company said (ADR-074)
    for position, req in enumerate(data["requirements"]):
        source = req["source"] or {}  # none: kept on the company's word
        db.add(
            Requirement(
                bid_id=fresh.bid_id,
                dce_analysis_id=fresh.id,
                position=position,
                ref=req["ref"],
                text=req["text"],
                category=req["category"],
                importance=req["importance"],
                source_file_id=uuid.UUID(source["dce_file_id"]) if source else None,
                page=source.get("page"),
            )
        )
    bid = db.get_one(Bid, fresh.bid_id)
    bid_facts.follow_dce(bid, data)
    data[bid_lots.READ_FOR] = said.lots
    _, opinion = review(db, org, bid, data)
    fresh.go_no_go_score = opinion.score if opinion else None
    fresh.data, fresh.warnings, fresh.calls = data, warnings, len(calls)
    fresh.model, fresh.prompt_version, fresh.status = model, prompt.version, "ready"
    set_job_status(db, JOB_KIND, analysis_id, "done")
    _tell(db, fresh)
    db.commit()


def _fail(db: Session, analysis_id: uuid.UUID, message: str, retrying: bool = False) -> None:
    """``retrying``: RQ will run the job again, so the analysis stays "processing"."""
    db.rollback()
    analysis = db.get(DceAnalysis, analysis_id, populate_existing=True)
    if analysis is not None:
        analysis.status, analysis.error = ("processing" if retrying else "error"), message
        set_job_status(db, JOB_KIND, analysis_id, "pending" if retrying else "error", message)
        if not retrying:
            _tell(db, analysis)
    db.commit()


# ---------- review: vault cross-check (CA5), Go / No-Go (US-3.3), bid pre-fill -------------


def _value(data: dict[str, Any], *path: str) -> Any:
    node: Any = data
    for key in path:
        if not isinstance(node, dict):
            return None
        node = node.get(key)
    return node


def trade_words(profile: CompanyProfile | None) -> list[str]:
    """What the company looks for, then the words of its trades."""
    if profile is None:
        return []
    trades = [k for t in profile.trades if t in TRADES for k in TRADES[t].keywords]
    return [*profile.keywords_include, *trades]


def _amounts(
    choice: bid_lots.Choice, data: dict[str, Any]
) -> tuple[int | None, framework_amounts.FrameworkAmounts | None]:
    """What the market is worth for the lots answered. The amount of the whole market is not
    the one of a lot, unless the DCE was read for this lot."""
    own = [lot.amount_cents for lot in choice.part]
    if own and None not in own:
        return sum(cents for cents in own if cents is not None), None
    if own and (choice.label is None or choice.read_for != choice.label):
        return None, None
    amount = _value(data, "key_info", "estimated_amount_eur_ht", "value")
    cents = round(amount * 100) if isinstance(amount, int | float) else None
    return cents, framework_amounts.from_analysis(data)


def lots_out(db: Session, bid: Bid, data: dict[str, Any]) -> LotsOut | None:
    """The lots to choose from, those of the company's trades first; None when there is one."""
    choice = bid_lots.choice_of(db, bid, data)
    if len(choice.lots) < 2:
        return None
    profile = db.scalar(select(CompanyProfile))
    looked_for = [w for w in map(normalize, trade_words(profile)) if w]
    refused = [w for w in map(normalize, profile.keywords_exclude if profile else []) if w]

    def shown(lot: Lot) -> LotOut:
        title = normalize(lot.title)
        return LotOut(
            label=lot.label,
            amount_eur_ht=lot.amount_cents / 100 if lot.amount_cents is not None else None,
            fits=any(w in title for w in looked_for) and not any(w in title for w in refused),
            chosen=lot in (choice.own or []),
        )

    return LotsOut(
        asked=choice.asked,
        read_again=choice.read_again,
        choices=sorted((shown(lot) for lot in choice.lots), key=lambda lot: not lot.fits),
    )


def review(
    db: Session, org: Organization, bid: Bid, data: dict[str, Any]
) -> tuple[list[gng.DocumentCheck], gng.Opinion | None]:
    """Computed at read time: the vault, the profile and the clock all move. No opinion while
    the company has not said which lots it answers (ADR-107)."""
    today = vault_rules.paris_today()
    vault = [
        gng.VaultEntry(d.kind, vault_svc.to_out(d, org, today).status, d.valid_until)
        for d in db.scalars(select(ComplianceDocument))
    ]
    # The bid's deadline wins: it is pre-filled from the DCE and may have been corrected since
    # (amendment notice); the DCE value is the fallback.
    deadline = bid.deadline_at or parse_datetime(
        _value(data, "key_info", "submission_deadline", "value")
    )
    documents = gng.check_documents(
        [
            (d["name"], d["phase"], d.get("compliance_kind"))
            for d in data.get("required_documents", [])
        ],
        vault,
        deadline,
    )
    choice = bid_lots.choice_of(db, bid, data)
    if choice.asked:
        return documents, None
    profile = db.scalar(select(CompanyProfile))
    amount, framework = _amounts(choice, data)
    visit = _value(data, "site_visit", "details") or ""
    visit_dates = [
        d for d in (parse_datetime(x) for x in _value(data, "site_visit", "dates") or []) if d
    ]
    text = " ".join(
        [str(_value(data, "key_info", "title", "value") or ""), bid.title]
        + [r["text"] for r in data.get("requirements", [])]
    )
    watch = [w for w in data.get("watch_points", []) if w["severity"] == "blocking"]
    opinion = gng.opinion(
        gng.Inputs(
            now=datetime.now(UTC),
            deadline=deadline,
            estimated_amount_cents=amount,
            min_amount_cents=profile.min_amount_cents if profile else None,
            max_amount_cents=profile.max_amount_cents if profile else None,
            profile_keywords=trade_words(profile),
            excluded_keywords=profile.keywords_exclude if profile else [],
            tender_text=text,
            documents=[d for d in documents if not choice.speaks_of_others(d.name)],
            blocking_watch_points=[
                w["text"]
                for w in watch
                if not choice.speaks_of_others(f"{w.get('title') or ''} {w['text']}")
            ],
            visit_mandatory=(
                _value(data, "site_visit", "mandatory") and not choice.speaks_of_others(str(visit))
            ),
            visit_dates=visit_dates,
            framework=framework,
            lot_titles=[lot.title for lot in choice.part],
        )
    )
    return documents, opinion
