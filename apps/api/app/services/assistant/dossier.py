"""The assistant inside a tender's dossier (ADR-075): what the analysis read, what the company
said of it, the pieces of the DCE with their page, the memoir, what is missing, the prices.
It reads what the screens show, with the same rights, and changes nothing."""

import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import PurePosixPath
from typing import Any

from sqlalchemy import select

from app.db.models import (
    AnalysisComment,
    Bid,
    DceAnalysis,
    DceFile,
    DcePage,
    DceVersion,
    MemoirSection,
    Requirement,
)
from app.domain import framework_amounts
from app.domain.analysis_diff import line
from app.domain.assistant import chapter_in, euros
from app.domain.dce import normalize
from app.domain.deadlines import parse_datetime
from app.domain.go_no_go import Opinion
from app.domain.page_search import search, stems
from app.domain.required_pieces import State
from app.exports.dc_forms import FORMS
from app.schemas.assistant import ToolOut
from app.schemas.to_fill import ToFillRowOut
from app.services import (
    analysis_comments,
    bid_facts,
    commitment,
    dce_analysis,
    missing,
    pricing,
    required_pieces,
    to_fill,
)
from app.services import bids as bids_svc
from app.services.assistant import arguments as arg
from app.services.assistant import gaps
from app.services.assistant.asker import Asker
from app.services.assistant.facts import Facts, moment, said
from app.services.assistant.records import NAMES, card, doubt, pick
from app.services.company_word import comments_of
from app.services.crm_clients import BID_NAMES
from app.services.required_pieces import PartState

ROWS = 25  # of a list: the screen has them all
# answered by adding a line in the profile (« À remplir »)
LISTS = ("staff", "equipment", "product", "reference")
ORIGINS = {"memoir": "le mémoire", "profile": "le profil", "dossier": "ce dossier"}
EXTRACTS = 6
TOLD = 4  # what the analysis says, with the extracts
DEPARTS = "cette clause écarte la règle générale : c'est elle qui s'applique à ce marché"
PAGE_SHOWN = 4_000  # characters of a page read whole
CHAPTER_SHOWN = 2_500
KINDS = {
    "rc": "règlement de la consultation (RC)",
    "ccap": "CCAP",
    "cctp": "CCTP",
    "ae": "acte d'engagement",
    "bpu": "bordereau de prix (BPU)",
    "dpgf": "DPGF",
    "dqe": "DQE",
    "annex": "annexe",
    "other": "autre pièce",
}
_VERDICTS = {"go": "favorable", "to_study": "à étudier", "no_go": "défavorable"}
# the state of a piece the RC asks for (ADR-098)
_STANDS: dict[State, str] = {
    "check": "à vérifier",
    "fill": "Pilao peut le remplir",
    "complete": "rempli par Pilao, à compléter",
    "hand": "modèle de l'acheteur, à remplir à la main",
    "join": "à joindre par l'entreprise",
    "wait": "en cours de rédaction",
    "sign": "rempli, à relire et à signer",
    "maybe": "demandé dans certains cas seulement",
    "ready": "prêt",
}
_IMPORTANCE = {"blocking": "bloquant : ", "warning": "", "info": ""}
_FROM = {
    "dce": "lu dans le DCE",
    "comment": "d'après un commentaire",
    "platform": "d'après la plateforme de l'acheteur",
    "notice": "d'après l'avis rectificatif",
}
_AFTER = {
    "carried": "repris dans la dernière analyse",
    "applied": "pris en compte",
    "replaced": "remplacé par un commentaire plus récent",
    "contradicted": "le DCE dit autre chose",
    "conflict": "à vérifier : le DCE a changé",
    "newer": "à vérifier : le DCE a changé",
    "gone": "n'est plus dans le DCE",
    "not_found": "pas trouvé dans le DCE",
    "silent": "à vérifier",
}
NOT_YET = {
    "pending": "en cours, pas encore prête",
    "processing": "en cours, pas encore prête",
    "error": "en échec : à relancer à l'écran",
}
NO_ANALYSIS = "pas encore faite : déposez le DCE, puis « Lancer l'analyse »"


# ---------- how it is said -----------------------------------------------------------------


def file_name(path: str) -> str:
    return PurePosixPath(path).name


def _where(source: Any) -> str | None:
    if not isinstance(source, dict) or not source.get("file"):
        return None
    page = source.get("page")
    return file_name(str(source["file"])) + (f", page {page}" if page else "")


def _cited(text: str, source: Any) -> str:
    where = _where(source)
    return f"{text} ({where})" if where else text


def _sourced(value: Any, how: Callable[[Any], str | None] = str) -> str | None:
    """« Ville de Lyon (RC.pdf, page 1) »; None when the DCE does not say."""
    if not isinstance(value, dict) or value.get("value") in (None, ""):
        return None
    told = how(value["value"])
    return _cited(told, value.get("source")) if told else None


def _day(value: Any) -> str | None:
    return moment(parse_datetime(value)) or (str(value) if value else None)


def dossier_of(ask: Asker, what: str) -> Bid | ToolOut:
    picked = pick(ask, what, ["bid"])
    if picked.one is None:
        return doubt(what, picked)
    return ask.db.get_one(Bid, picked.one.id)


def cards_of(ask: Asker, bid: Bid) -> list[Any]:
    one = pick(ask, f"r-{bid.id.hex[:8]}", ["bid"]).one
    return [card(one)] if one else []


def analysis_of(ask: Asker, bid: Bid) -> DceAnalysis | None:
    return ask.db.scalars(
        select(DceAnalysis)
        .where(DceAnalysis.bid_id == bid.id)
        .order_by(DceAnalysis.created_at.desc())
    ).first()


def _state(analysis: DceAnalysis | None) -> str:
    if analysis is None:
        return NO_ANALYSIS
    return "prête" if analysis.status == "ready" else NOT_YET.get(analysis.status, NO_ANALYSIS)


# ---------- each part ----------------------------------------------------------------------


def _visit(data: dict[str, Any]) -> str | None:
    visit = data.get("site_visit") or {}
    if visit.get("mandatory") is None and not visit.get("details") and not visit.get("dates"):
        return None
    word = {True: "obligatoire", False: "pas obligatoire", None: "facultative ou non précisée"}
    more = [d for d in map(_day, visit.get("dates") or []) if d]
    text = " ; ".join(x for x in (word[visit.get("mandatory")], visit.get("details"), *more) if x)
    return _cited(text, visit.get("source"))


def _amount(data: dict[str, Any]) -> str | None:
    info = data.get("key_info") or {}
    written = _sourced(info.get("estimated_amount_eur_ht"), lambda v: _euros_ht(v))
    if written:
        return written
    frame = framework_amounts.from_analysis(data)
    return (
        _cited(framework_amounts.describe(frame, standalone=True), frame.source) if frame else None
    )


def _euros_ht(value: Any) -> str | None:
    return f"{euros(round(value * 100))} HT" if isinstance(value, int | float) else None


def _criteria(data: dict[str, Any]) -> list[str]:
    out = []
    for c in data.get("award_criteria") or []:
        text = c["name"] + _weight(c)
        subs = [s["name"] + _weight(s) for s in c.get("subcriteria") or []]
        out.append(_cited(text + (f", dont {' ; '.join(subs)}" if subs else ""), c.get("source")))
    return out


def _weight(criterion: dict[str, Any]) -> str:
    weight = criterion.get("weight_pct")
    return f" : {weight:g} %".replace(".", ",") if isinstance(weight, int | float) else ""


def _opinion(opinion: Opinion | None) -> str:
    if opinion is None:  # the market has several lots and none is chosen (ADR-107)
        return "pas encore : demander à quel lot l'entreprise répond, puis l'enregistrer"
    return f"{_VERDICTS.get(opinion.verdict, opinion.verdict)}, {opinion.score}/100"


def _lots(data: dict[str, Any]) -> list[str]:
    out = []
    for lot in (data.get("key_info") or {}).get("lots") or []:
        name = " : ".join(x for x in (_lot(lot.get("number")), lot["title"]) if x)
        amount = _euros_ht(lot.get("estimated_amount_eur_ht"))
        out.append(_cited(f"{name}, {amount}" if amount else name, lot.get("source")))
    return out


def _lot(number: Any) -> str | None:
    text = str(number or "").strip()
    return (text if text.lower().startswith("lot") else f"Lot {text}") if text else None


def _date_note(ask: Asker, bid: Bid) -> str | None:
    note = bid_facts.deadline_note(ask.db, bid)
    if note is None:
        return None
    if note.state == "differs":
        return f"le DCE donne une autre date : {moment(note.read)}. À choisir en haut du dossier."
    later = bool(note.former and bid.deadline_at and bid.deadline_at > note.former)
    source = note.source.model_dump() if note.source else None
    return _cited(
        f"{'reportée' if later else 'avancée'}, avant c'était le {moment(note.former)} ; "
        f"{_FROM.get(note.by or '', 'corrigée')}",
        source,
    )


def summary(ask: Asker, bid: Bid) -> Facts:
    """The whole dossier in a few lines: each says where to look further."""
    out: Facts = {}
    analysis = analysis_of(ask, bid)
    progress = bids_svc.progress(ask.db, bid, ask.prices)
    if bid.kind == "consultation":
        return said(
            contact=bid.contact_name,
            email=bid.contact_email,
            telephone=bid.contact_phone,
            adresse_des_travaux=bid.site_address,
            pieces_recues=len(files_of(ask, bid)) or None,
        )
    out["date_limite_changee"] = _date_note(ask, bid)
    out["analyse"] = _state(analysis)
    if analysis is not None and analysis.data is not None and analysis.status == "ready":
        data = analysis.data
        info = data.get("key_info") or {}
        _, opinion = dce_analysis.review(ask.db, ask.org, bid, data)
        out |= {
            "avis_go_no_go": _opinion(opinion),
            "montant_estime": _amount(data) or "non indiqué dans le DCE",
            "duree": _sourced(info.get("duration")),
            "procedure": _sourced(info.get("procedure")),
            "lots": _lots(data)[:8],
            "criteres": _criteria(data),
            "visite": _visit(data) or "le DCE n'en parle pas",
            "questions_jusqu_au": _sourced(data.get("questions_deadline"), _day),
            "pieces_a_fournir": len(data.get("required_documents") or []),
            "exigences": len(data.get("requirements") or []),
            "points_de_vigilance": len(data.get("watch_points") or []),
        }
    out |= {
        "commentaires": len(comments_of(ask.db, bid.id)) or None,
        "memoire": "prêt" if progress.memoir_ready else "pas encore prêt",
        "informations_a_remplir": progress.to_fill or None,
        "reponses_a_confirmer": progress.to_confirm or None,
        "prochaine_etape": _next(progress),
    }
    return said(**out)


def essentials(ask: Asker, bid: Bid) -> Facts:
    return said(
        type="consultation" if bid.kind == "consultation" else "appel d'offres",
        objet=bid.title,
        acheteur=bid.buyer_name,
        reference=bid.reference,
        lot=bid.lot_label,
        etat=BID_NAMES.get(bid.status, bid.status),
        date_limite=moment(bid.deadline_at),
        date_limite_passee=(
            True if bid.deadline_at and bid.deadline_at < datetime.now(UTC) else None
        ),
    ) | summary(ask, bid)


def _next(progress: Any) -> str:
    if not progress.dce_ready:
        return "déposer ou récupérer le DCE"
    if not progress.analysis_ready:
        return "lancer l'analyse du DCE"
    if progress.to_fill or progress.to_confirm:
        return "répondre dans l'étape « À remplir »"
    if not progress.memoir_ready:
        return "préparer le mémoire technique"
    if progress.price_files and not progress.prices_ready:
        return "remplir les prix"
    if not progress.documents_ready:
        return "préparer les documents administratifs"
    return "relire et télécharger" if not progress.exported else "déposer l'offre sur la plateforme"


Data = dict[str, Any]


def _conditions(ask: Asker, bid: Bid, data: Data) -> Facts:
    info = data.get("key_info") or {}
    memoir = data.get("memoir_requirements") or {}
    return said(
        objet=_sourced(info.get("title")),
        acheteur=_sourced(info.get("buyer_name")),
        procedure=_sourced(info.get("procedure")),
        date_limite_du_dce=_sourced(info.get("submission_deadline"), _day),
        date_limite_changee=_date_note(ask, bid),
        plateforme=_sourced(info.get("submission_platform")),
        montant_estime=_amount(data) or "non indiqué dans le DCE",
        duree=_sourced(info.get("duration")),
        lots=_lots(data),
        visite=_visit(data) or "le DCE n'en parle pas",
        questions_jusqu_au=_sourced(data.get("questions_deadline"), _day),
        pages_du_memoire_au_plus=memoir.get("max_pages"),
        mise_en_forme_du_memoire=memoir.get("format_constraints"),
    )


def _criteria_part(ask: Asker, bid: Bid, data: Data) -> Facts:
    return (
        {"criteres": _criteria(data)}
        if data.get("award_criteria")
        else {"criteres": "le DCE n'en donne pas"}
    )


def _requirements(ask: Asker, bid: Bid, data: Data) -> Facts:
    analysis = analysis_of(ask, bid)
    assert analysis is not None
    files = {f.id: f.path for f in files_of(ask, bid)}
    rows = ask.db.scalars(
        select(Requirement)
        .where(Requirement.dce_analysis_id == analysis.id)
        .order_by(Requirement.position)
    ).all()
    told = [
        _cited(
            r.text,
            {"file": files.get(r.source_file_id), "page": r.page} if r.source_file_id else None,
        )
        for r in rows
    ]
    return {"nombre": len(told), "exigences": told[: ROWS * 2]}


def _stands(part: PartState, alone: bool) -> str:
    said_so = _STANDS[part.state]
    if part.count:
        said_so += f" ({part.count} point{'s' if part.count > 1 else ''})"
    if part.detail:
        said_so += f". {part.detail}"
    return said_so if alone else f"{part.label} : {said_so}"


def _documents(ask: Asker, bid: Bid, data: Data) -> Facts:
    pieces = required_pieces.pieces_of(ask.db, ask.org, bid, ask.prices)
    asked = data.get("required_documents") or []
    return said(
        nombre=len(pieces),
        pieces=[
            said(
                piece=_cited(p.name, d.get("source")),
                phase=p.phase,
                etat=" ; ".join(_stands(part, len(p.parts) == 1) for part in p.parts),
            )
            for p, d in zip(pieces, asked, strict=True)
        ][:ROWS],
    ) | _prepared(ask, bid)


def _prepared(ask: Asker, bid: Bid) -> Facts:
    """DC1, DC2, the buyer's act… already made, and what they still ask."""
    made = missing.made_documents(ask.db, bid)
    return said(
        documents_deja_prepares_par_pilao=[
            FORMS[d.kind][0] if d.kind in FORMS else commitment.LABEL for d in made
        ],
        a_completer_dans_ces_documents=gaps.asked_by(made, ask.prices)[:ROWS],
    )


def _watch_points(ask: Asker, bid: Bid, data: Data) -> Facts:
    opinion = dce_analysis.review(ask.db, ask.org, bid, data)[1]
    return said(
        avis_go_no_go=_opinion(opinion),
        raisons=[
            f"{f.label} : {f.detail}"
            for f in (opinion.factors if opinion else [])
            if f.status in ("warning", "blocking")
        ],
    ) | {
        "points": [
            _cited(
                _IMPORTANCE.get(w.get("severity") or "", "")
                + " : ".join(x for x in (w.get("title"), w["text"]) if x),
                w.get("source"),
            )
            for w in data.get("watch_points") or []
        ][:ROWS]
    }


def _heard(comment: AnalysisComment, analysis: DceAnalysis | None) -> str:
    if comment.status == "reading":
        return "relecture en cours"
    if comment.status == "error":
        return "la relecture a échoué"
    if analysis is not None and analysis_comments.waiting(comment, analysis):
        return "noté : il attend la prochaine analyse"
    if comment.follow_up:
        return _AFTER.get(comment.follow_up, comment.follow_up)
    return {
        "noted": "noté",
        "kept": "le DCE ne le confirme pas",
        "answered": "répondu",
        "company": "appliqué, d'après l'entreprise",
    }.get(comment.verdict or "", "mis de côté" if comment.set_aside else "corrigé")


def _comments(ask: Asker, bid: Bid) -> Facts:
    analysis = analysis_of(ask, bid)
    told = [
        said(
            sur=c.label,
            commentaire=c.text,
            etat=_heard(c, analysis),
            reponse=_cited(c.answer, c.source) if c.answer else None,
        )
        for c in comments_of(ask.db, bid.id)
    ]
    return {"nombre": len(told), "commentaires": told[-ROWS:]}


def _changes(ask: Asker, bid: Bid) -> Facts:
    analysis = analysis_of(ask, bid)
    if analysis is None or analysis.status != "ready":
        return {"analyse": _state(analysis)}
    found = dce_analysis.changes(ask.db, analysis)
    if found is None:
        return {"changements": "c'est la première analyse de ce dossier : rien à comparer"}
    if not found:
        return {"changements": "rien n'a changé par rapport à l'analyse d'avant"}
    return {"nombre": len(found), "changements": [line(c) for c in found[:ROWS]]}


def _memoir(ask: Asker, bid: Bid) -> Facts:
    memoir = missing.latest_memoir(ask.db, bid)
    analysis = analysis_of(ask, bid)
    asked = ((analysis.data if analysis else None) or {}).get("memoir_requirements") or {}
    out = said(
        plan_impose=asked.get("imposed_outline") or None,
        pages_au_plus=asked.get("max_pages"),
        mise_en_forme=asked.get("format_constraints"),
    )
    if memoir is None:
        return out | {"memoire": "pas encore préparé"}
    states = {
        "ready": "rédigé",
        "generating": "en cours",
        "error": "en échec",
        "pending": "à rédiger",
    }
    sections = ask.db.scalars(
        select(MemoirSection)
        .where(MemoirSection.memoir_id == memoir.id)
        .order_by(MemoirSection.position)
    )
    return out | {
        "memoire": f"version {memoir.version}",
        "chapitres": [
            f"{s.title} : {states.get(s.status, s.status)}"
            + (", corrigé par l'entreprise" if s.edited_by_user else "")
            for s in sections
        ],
    }


def _asked_in(row: ToFillRowOut) -> str | None:
    if row.asked is None:
        return None
    source = row.asked.source
    return _cited(row.asked.text, source.model_dump() if source else None)


def _missing(ask: Asker, bid: Bid) -> Facts:
    """The table of the step « À remplir » (ADR-100), then what only the documents ask."""
    board = to_fill.Board(ask.db, bid, ask.prices)
    todo = [r for r in board.rows if r.state == "todo"]
    waits = [r for r in board.rows if r.state == "ask"]
    told = {i.key for i in board.items} | {r.key.removeprefix("line:") for r in board.rows}
    documents = gaps.asked_by(missing.made_documents(ask.db, bid), ask.prices, told)
    return said(
        nombre=len(todo) + len(waits) + len(documents),
        a_confirmer=[
            said(engagement=r.value, sujet=r.label, vient_de=ORIGINS.get(r.origin or ""))
            for r in waits
        ][:ROWS],
        manques_des_documents=documents[:ROWS],
    ) | {
        "a_completer": [
            said(
                manque=r.label,
                explication=r.help,
                exemple=r.example,
                attention=r.warning,
                demande_dans_le_dce=_asked_in(r),
                a_ajouter_dans="le coffre-fort" if r.form == "vault" else None,
                une_ligne_du_profil=True if r.form in LISTS else None,
            )
            for r in todo
        ][: ROWS * 2]
    }


def files_of(ask: Asker, bid: Bid) -> list[DceFile]:
    version = ask.db.scalars(
        select(DceVersion).where(DceVersion.bid_id == bid.id).order_by(DceVersion.version.desc())
    ).first()
    if version is None:
        return []
    return list(
        ask.db.scalars(
            select(DceFile).where(DceFile.dce_version_id == version.id).order_by(DceFile.path)
        )
    )


def _files_part(ask: Asker, bid: Bid) -> Facts:
    files = files_of(ask, bid)
    return said(nombre=len(files)) | {
        "fichiers": [
            said(
                fichier=file_name(f.path),
                type=KINDS.get(f.detected_kind, f.detected_kind),
                pages=f.page_count,
                illisible=True if f.text_status in ("error", "unsupported") else None,
            )
            for f in files
        ][: ROWS * 2]
    }


def _prices(ask: Asker, bid: Bid) -> Facts:
    out = pricing.prices_for_bid(ask.db, bid)
    told = []
    for f in out.files:
        sheet = f.sheet
        if sheet is None or sheet.status != "ready":
            told.append({"fichier": file_name(f.path), "etat": "pas encore lu"})
            continue
        told.append(
            said(
                fichier=file_name(f.path),
                total_ht=euros(sheet.total_cents),
                options_ht=euros(sheet.options_total_cents) if sheet.options_total_cents else None,
                lignes_sans_prix=sheet.missing_prices or None,
                lignes_sans_quantite=sheet.missing_quantities or None,
                lignes=[
                    said(
                        quoi=x.label,
                        quantite=x.quantity,
                        unite=x.unit,
                        heures=x.hours,
                        total_ht=euros(x.total_cents),
                    )
                    for x in sheet.lines
                    if not x.excluded
                ][:ROWS],
            )
        )
    return {"prix": told or "aucun fichier de prix dans ce DCE"}


_READ: dict[str, tuple[Callable[[Asker, Bid, Data], Facts], str]] = {
    "conditions": (_conditions, "analyse"),
    "criteria": (_criteria_part, "analyse"),
    "requirements": (_requirements, "analyse"),
    "documents": (_documents, "documents"),
    "watch_points": (_watch_points, "analyse"),
}
_PLAIN: dict[str, tuple[Callable[[Asker, Bid], Facts], str]] = {
    "comments": (_comments, "analyse"),
    "changes": (_changes, "analyse"),
    "memoir": (_memoir, "memoire"),
    "missing": (_missing, "remplir"),
    "files": (_files_part, "dce"),
    "prices": (_prices, "prix"),
}


def read_tender(ask: Asker, args: arg.Tender) -> ToolOut:
    bid = dossier_of(ask, args.what)
    if isinstance(bid, ToolOut):
        return bid
    part = args.part or "summary"
    href = f"/dossiers/{bid.id}"
    if part == "prices" and not ask.prices:
        return ToolOut(ok=False, facts={"probleme": "Ce compte ne voit pas les prix."})
    if part in _PLAIN:
        read, step = _PLAIN[part]
        facts = {"dossier": bid.title} | read(ask, bid)
        return ToolOut(ok=True, facts=facts, open=f"{href}?onglet={step}", cards=cards_of(ask, bid))
    if part not in _READ:
        facts = {"fiche": NAMES["bid"]} | essentials(ask, bid)
        return ToolOut(ok=True, facts=facts, open=href, cards=cards_of(ask, bid))
    analysis = analysis_of(ask, bid)
    if analysis is None or analysis.status != "ready" or analysis.data is None:
        facts = {"dossier": bid.title, "analyse": _state(analysis)}
        if part == "documents":  # DC1, DC2… are made without the analysis too
            facts |= _prepared(ask, bid)
        return ToolOut(ok=True, facts=facts, open=href, cards=cards_of(ask, bid))
    get, step = _READ[part]
    return ToolOut(
        ok=True,
        facts={"dossier": bid.title} | get(ask, bid, analysis.data),
        open=f"{href}?onglet={step}",
        cards=cards_of(ask, bid),
    )


# ---------- the pieces, word for word --------------------------------------------------------


def pieces_named(files: list[DceFile], said_name: str) -> list[DceFile]:
    """« le CCTP », « le règlement », « Annexe 2 »: the pieces these words name."""
    wanted = stems(said_name)
    kind = next((k for k in KINDS if f" {k} " in f" {normalize(said_name)} "), None)
    if kind is None and "reglement" in normalize(said_name):
        kind = "rc"
    named = [f for f in files if wanted and all(w in normalize(f.path) for w in wanted)]
    return named or [f for f in files if kind and f.detected_kind == kind]


def _told(ask: Asker, bid: Bid, words: str) -> list[str]:
    """What the analysis already says on these words, with its page. It has read the pieces
    together: the penalty of this market, not the general rule an article recalls first."""
    analysis = analysis_of(ask, bid)
    if analysis is None or analysis.status != "ready" or analysis.data is None:
        return []
    wanted = stems(words)
    found = []
    for row in _watch_points(ask, bid, analysis.data)["points"] + (
        _requirements(ask, bid, analysis.data)["exigences"]
    ):
        own = normalize(row).split()
        held = sum(any(w.startswith(s) for w in own) for s in wanted)
        if held and held * 3 >= len(wanted):  # a question often comes with its synonyms
            found.append((held, row))
    best = max((held for held, _ in found), default=0)
    kept = [f for f in found if f[0] * 2 > best]
    return [row for _, row in sorted(kept, key=lambda f: -f[0])][:TOLD]


def search_tender(ask: Asker, args: arg.TenderSearch) -> ToolOut:
    bid = dossier_of(ask, args.what)
    if isinstance(bid, ToolOut):
        return bid
    if args.words is None and (args.page is None or args.file is None):
        return ToolOut(ok=False, facts={"a_demander": "Que faut-il chercher dans les pièces ?"})
    files = files_of(ask, bid)
    if not files:
        return ToolOut(
            ok=False, facts={"probleme": "Ce dossier n'a pas encore de DCE : il est à déposer."}
        )
    chosen = pieces_named(files, args.file) if args.file else files
    if not chosen:
        return ToolOut(
            ok=False,
            facts={
                "a_demander": "Aucune pièce de ce nom : demandez laquelle.",
                "pieces": [file_name(f.path) for f in files][: ROWS * 2],
            },
        )
    names = {f.id: file_name(f.path) for f in chosen}
    query = select(DcePage).where(DcePage.dce_file_id.in_(names)).order_by(DcePage.page)
    if args.page is not None:
        query = query.where(DcePage.page == args.page)
    order = {f.id: n for n, f in enumerate(chosen)}
    pages = sorted(ask.db.scalars(query), key=lambda p: (order[p.dce_file_id], p.page))
    if args.page is not None and args.file is not None:
        found = [
            {"ou": f"{names[p.dce_file_id]}, page {p.page}", "texte": p.text[:PAGE_SHOWN]}
            for p in pages[:2]
        ]
    else:
        found = [
            {"ou": f"{p.file}, page {p.page}", "texte": p.text}
            | ({"deroge": DEPARTS} if p.departs else {})
            for p in search(
                ((names[p.dce_file_id], p.page, p.text) for p in pages),
                args.words or "",
                EXTRACTS,
            )
        ]
    told = _told(ask, bid, args.words) if args.words else []
    facts: Facts = {"dossier": bid.title}
    facts |= {"dit_par_l_analyse": told} if told else {}
    facts["extraits"] = found
    if not found:
        facts["rien_trouve"] = "Ces mots ne sont dans aucune pièce lue : essayez d'autres mots."
    unread = [names[f.id] for f in chosen if f.text_status in ("error", "unsupported")]
    if unread:
        facts["pieces_illisibles"] = unread[:10]
    return ToolOut(
        ok=True, facts=facts, open=f"/dossiers/{bid.id}?onglet=dce", cards=cards_of(ask, bid)
    )


# ---------- the chapters of the memoir --------------------------------------------------------


def chapters_of(ask: Asker, bid: Bid) -> list[MemoirSection]:
    """The chapters of the latest memoir, in its order; none before its plan."""
    memoir = missing.latest_memoir(ask.db, bid)
    if memoir is None:
        return []
    return list(
        ask.db.scalars(
            select(MemoirSection)
            .where(MemoirSection.memoir_id == memoir.id)
            .order_by(MemoirSection.position)
        )
    )


def chapters_named(sections: list[MemoirSection], title: str) -> list[MemoirSection]:
    """The chapter of this title; else those whose title says these words, or begins them."""
    exact = [s for s in sections if normalize(s.title) == normalize(title)]
    wanted = stems(title)
    return (
        exact
        or [s for s in sections if all(w in normalize(s.title).split() for w in wanted)]
        or [s for s in sections if all(w in normalize(s.title) for w in wanted)]
    )


def open_chapter(ask: Asker, bid: Bid) -> MemoirSection | None:
    """« ce chapitre »: the one open on the screen, of this dossier's latest memoir."""
    wanted = chapter_in(ask.page)
    if wanted is None:
        return None
    return next((s for s in chapters_of(ask, bid) if s.id == wanted), None)


def chapter_screen(bid: Bid, section_id: uuid.UUID | None) -> str:
    """The memoir, open at this chapter."""
    return f"/dossiers/{bid.id}?onglet=memoire" + (f"&chapitre={section_id}" if section_id else "")


def read_chapter(ask: Asker, args: arg.Chapter) -> ToolOut:
    bid = dossier_of(ask, args.what)
    if isinstance(bid, ToolOut):
        return bid
    sections = chapters_of(ask, bid)
    if not sections:
        return ToolOut(ok=False, facts={"probleme": "Le mémoire n'est pas encore préparé."})
    named = chapters_named(sections, args.chapter)
    if len(named) != 1:
        return ToolOut(
            ok=False,
            facts={
                "a_demander": "Demandez quel chapitre.",
                "chapitres": [s.title for s in named or sections],
            },
        )
    text = named[0].content_md or ""
    return ToolOut(
        ok=True,
        facts=said(
            chapitre=named[0].title,
            texte=text[:CHAPTER_SHOWN] or "pas encore rédigé",
            suite_a_l_ecran=True if len(text) > CHAPTER_SHOWN else None,
        ),
        open=chapter_screen(bid, named[0].id),
        cards=cards_of(ask, bid),
    )
