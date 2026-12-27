"""A file opened on the screen for the person (ADR-077): a piece of the DCE at its page, the PDF
of a quote, an invoice or an order, the memoir or a form Pilao made, a paper of the vault."""

import uuid
from typing import Any, cast

from sqlalchemy import select

from app.db.models import (
    Bid,
    ComplianceDocument,
    CrmInvoice,
    CrmOrder,
    DceFile,
    DcePage,
    File,
    GeneratedDocument,
    Quote,
    QuoteLink,
)
from app.domain.assistant import kind_said, signed_said, this_one, unsigned, written_day
from app.domain.dce import normalize
from app.domain.page_search import stems
from app.exports.dc_forms import PROOF_LABELS
from app.schemas.assistant import ToolOut
from app.schemas.crm_search import SearchItemOut, SearchKind
from app.services.assistant import arguments as arg
from app.services.assistant.asker import Asker
from app.services.assistant.dossier import cards_of, file_name, files_of, pieces_named
from app.services.assistant.facts import said
from app.services.assistant.records import Picked, card, doubt, looked_at, pick
from app.services.crm_search import by_kind
from app.services.documents import PARIS

# what Pilao makes for a dossier: its name, and the words that name it
_MADE = {
    "memoir_pdf": ("le mémoire technique", "memoire"),
    "memoir_frame_docx": ("le mémoire dans le cadre de l'acheteur", "cadre"),
    "memoir_docx": ("le mémoire technique (Word)", "word"),
    "dc1": ("le DC1", "dc1"),
    "dc2": ("le DC2", "dc2"),
    "staff_list": ("la liste du personnel", "personnel"),
    "equipment_list": ("la liste du matériel", "materiel"),
    "references_list": ("la liste des références", "references"),
    "planning": ("le planning", "planning"),
    "commitment": ("l'acte d'engagement rempli", "engagement"),
}
_MEMOIR = ["memoir_pdf", "memoir_frame_docx", "memoir_docx"]
PRICED: tuple[SearchKind, ...] = ("quote", "invoice", "order")
SHOWN = 20


def page_of(file_id: uuid.UUID, page: int | None = None) -> str:
    return f"/fichier/{file_id}" + (f"?page={page}" if page else "")


def _none(problem: str, cards: list[Any] | None = None, **more: Any) -> ToolOut:
    return ToolOut(ok=False, facts={"probleme": problem, **more}, cards=cards or [])


def _ask_which(question: str, names: list[str], cards: list[Any] | None = None) -> ToolOut:
    facts = {"a_demander": question, "choix": names[:SHOWN]}
    return ToolOut(ok=False, facts=facts, cards=cards or [])


# ---------- a quote, an invoice, an order --------------------------------------------------


def opened(ask: Asker, item: SearchItemOut) -> ToolOut:
    """Its PDF. Without one, its page and why: something always opens."""
    draft = False
    file_id: uuid.UUID | None
    if item.kind == "quote":
        quote = ask.db.get_one(Quote, item.id)
        file_id, state = quote.file_id, quote.status
    elif item.kind == "invoice":
        invoice = ask.db.get_one(CrmInvoice, item.id)
        file_id, state = invoice.pdf_file_id, invoice.file_status
        draft = invoice.status == "draft"
    else:
        order = ask.db.get_one(CrmOrder, item.id)
        file_id, state = order.pdf_file_id, order.file_status
    if file_id is not None and state == "ready":  # else the PDF kept is the one of before
        facts = said(fichier_ouvert=item.title, detail=item.detail)
        return ToolOut(ok=True, facts=facts, open=page_of(file_id), cards=[card(item)])
    if draft:
        why = "C'est un brouillon : son PDF se fait quand elle est émise. Voici sa page."
    elif state in ("drafting", "making"):
        why = "Son PDF se prépare : voici sa page."
    else:
        why = "Son PDF n'est pas fait : voici sa page."
    facts = said(page_ouverte=item.title, detail=item.detail, a_savoir=why)
    return ToolOut(ok=True, facts=facts, open=item.href, cards=[card(item)])


# ---------- the copy of a quote its client signed (ADR-093) ---------------------------------


def wants_signed(ask: Asker, args: arg.RecordToOpen | arg.FileToOpen) -> bool:
    piece = args.piece or "" if isinstance(args, arg.FileToOpen) else ""
    copy = signed_said(piece) and (not unsigned(piece) or kind_said(piece) == "quote")
    said_so = args.signed or signed_said(args.what) or copy
    of_quote = args.kind in (None, "quote") and kind_said(args.what) in (None, "quote")
    return said_so and of_quote and "quote" in ask.kinds


def _signatures(ask: Asker) -> dict[uuid.UUID, QuoteLink]:
    """The last signature of each quote."""
    rows = ask.db.scalars(
        select(QuoteLink)
        .where(QuoteLink.answer == "accepted")
        .order_by(QuoteLink.answered_at.asc())
    )
    return {link.quote_id: link for link in rows}


def _signed_one(ask: Asker, what: str, signed: dict[uuid.UUID, QuoteLink]) -> Picked:
    """The quote named; among several, those that are signed."""
    rest = unsigned(what)
    if rest and not this_one(rest):
        picked = pick(ask, rest, ["quote"])
        found = [i for i in picked.several if i.id in signed]
        if not found:
            return picked
    else:
        here = looked_at(ask, ["quote"])
        if here is not None:
            return Picked(one=here)
        found = [i for i in by_kind(ask.db, "quote", "") if i.id in signed]
    return Picked(one=found[0]) if len(found) == 1 else Picked(several=found)


def signed_quote(ask: Asker, what: str) -> ToolOut:
    """« le devis signé »: the copy with the client's signature, else the quote and why."""
    signed = _signatures(ask)
    picked = _signed_one(ask, what, signed)
    item = picked.one
    if item is None:
        if not picked.several and not picked.near and not signed:
            return _ask_which("Aucun devis n'est encore signé en ligne : lequel ouvrir ?", [])
        return doubt(what, picked)
    link = signed.get(item.id)
    quote = ask.db.get_one(Quote, item.id)
    if link is None:
        out = opened(ask, item)
        why = (
            "Ce devis est noté accepté, sans signature en ligne : il n'y a pas de copie signée."
            if quote.stage == "accepted"
            else "Le client n'a pas encore signé ce devis en ligne."
        )
        known = " ".join(x for x in (why, out.facts.get("a_savoir")) if x)
        return out.model_copy(update={"facts": out.facts | {"a_savoir": known}})
    when = link.answered_at.astimezone(PARIS).date() if link.answered_at else None
    note: str | None = None
    if link.signed_file_id is None:
        note = "La copie signée se prépare : voici la page du devis."
    elif link.file_id != quote.file_id:
        note = "Le devis a changé depuis : c'est la version que le client a signée."
    facts = said(
        fichier_ouvert=f"le devis signé « {item.title} »",
        detail=item.detail,
        signature=f"signé par {link.signer_name}" + (f" le {written_day(when)}" if when else ""),
        a_savoir=note,
    )
    where = page_of(link.signed_file_id) if link.signed_file_id else item.href
    return ToolOut(ok=True, facts=facts, open=where, cards=[card(item)])


# ---------- a dossier: the pieces of the DCE, what Pilao made ------------------------------


def _generated(ask: Asker, bid: Bid, piece: str) -> tuple[bool, ToolOut | None]:
    """Whether the words name something Pilao makes (« le mémoire », « le DC1 »), and the last
    one made, opened."""
    heard = normalize(piece).split()
    kinds = [k for k, (_, word) in _MADE.items() if word in heard]
    if not kinds:
        return False, None
    if any(k in _MEMOIR for k in kinds):  # « le mémoire »: whichever was made, the PDF first
        kinds = [*kinds, *_MEMOIR]
    made = ask.db.scalars(
        select(GeneratedDocument)
        .where(
            GeneratedDocument.bid_id == bid.id,
            GeneratedDocument.kind.in_(kinds),
            GeneratedDocument.status == "ready",
            GeneratedDocument.file_id.is_not(None),
        )
        .order_by(GeneratedDocument.created_at.desc())
    ).all()
    made = [d for d in made if ask.prices or not d.meta.get("priced")]  # it holds the amount
    if not made:
        return True, None
    best = min(made, key=lambda d: kinds.index(d.kind))
    facts = said(fichier_ouvert=_MADE[best.kind][0], dossier=bid.title)
    where = page_of(cast(uuid.UUID, best.file_id))
    return True, ToolOut(ok=True, facts=facts, open=where, cards=cards_of(ask, bid))


def _first_page(ask: Asker, piece: DceFile, words: str) -> int | None:
    """The first page of the piece that holds every word."""
    wanted = stems(words)
    if not wanted:
        return None
    pages = ask.db.scalars(
        select(DcePage).where(DcePage.dce_file_id == piece.id).order_by(DcePage.page)
    )
    return next((p.page for p in pages if all(w in normalize(p.text) for w in wanted)), None)


def _of_dossier(ask: Asker, bid: Bid, args: arg.FileToOpen) -> ToolOut:
    cards, files = cards_of(ask, bid), files_of(ask, bid)
    names = [file_name(f.path) for f in files]
    if args.piece is None:
        if not files:
            return _none("Ce dossier n'a pas encore de DCE : il est à déposer.", cards)
        return _ask_which("Demandez quelle pièce ouvrir.", names, cards)
    ours, made = _generated(ask, bid, args.piece)
    if made is not None:
        return made
    chosen = pieces_named(files, args.piece)
    if len(chosen) > 1 and args.words:  # « le CCTP, là où on parle des vitres »
        chosen = [f for f in chosen if _first_page(ask, f, args.words)] or chosen
    if len(chosen) > 1:
        return _ask_which(
            "Plusieurs pièces portent ce nom : demandez laquelle.",
            [file_name(f.path) for f in chosen],
            cards,
        )
    if chosen:
        piece = chosen[0]
        page = args.page or (_first_page(ask, piece, args.words) if args.words else None)
        return ToolOut(
            ok=True,
            facts=said(
                fichier_ouvert=file_name(piece.path),
                page=page,
                pages=piece.page_count,
                dossier=bid.title,
                mots_absents=True if args.words and page is None else None,
            ),
            open=page_of(piece.file_id, page),
            cards=cards,
        )
    if ours:
        return _none(
            "Ce document n'est pas encore préparé : il se fait dans l'étape Export du dossier.",
            cards,
        )
    return _ask_which("Aucune pièce de ce nom : demandez laquelle.", names, cards)


# ---------- the vault ----------------------------------------------------------------------


def _paper(ask: Asker, words: str) -> ToolOut | None:
    """« le Kbis », « l'attestation URSSAF »: the last one of that kind."""
    if not ask.bids:  # the vault goes with the tenders
        return None
    wanted = stems(words)
    rows = ask.db.execute(
        select(ComplianceDocument, File)
        .join(File, File.id == ComplianceDocument.file_id)
        .order_by(ComplianceDocument.created_at.desc())
    ).all()
    found = [
        (paper, file)
        for paper, file in rows
        if wanted
        and all(
            w in normalize(f"{PROOF_LABELS.get(paper.kind, '')} {file.filename}") for w in wanted
        )
    ]
    if not found:
        return None
    paper, file = found[0]
    if len({p.kind for p, _ in found}) > 1:
        choices = [PROOF_LABELS.get(p.kind, f.filename) for p, f in found]
        return _ask_which("Plusieurs papiers correspondent : demandez lequel.", choices)
    name = PROOF_LABELS.get(paper.kind, file.filename)
    return ToolOut(ok=True, facts={"fichier_ouvert": name}, open=page_of(file.id))


def open_file(ask: Asker, args: arg.FileToOpen) -> ToolOut:
    if args.kind == "paper":
        paper = _paper(ask, args.piece or args.what)
        return paper or _none("Ce papier n'est pas dans le coffre-fort : il est à y déposer.")
    if wants_signed(ask, args):
        return signed_quote(ask, args.what)
    kinds: list[SearchKind] = [args.kind] if args.kind else [*PRICED, "bid"]
    if args.piece is not None and args.kind is None:  # a piece: only a dossier has some
        kinds = ["bid"]
    if not ask.prices and (args.kind in PRICED or kind_said(args.what) in PRICED):
        return _none("Ce compte n'ouvre pas les documents avec des prix.")
    kinds = [k for k in kinds if k in ask.kinds]
    picked = pick(ask, args.what, kinds)
    if picked.one is None:
        paper = _paper(ask, args.what) if args.kind is None and args.piece is None else None
        return paper or doubt(args.what, picked)
    if picked.one.kind == "bid":
        return _of_dossier(ask, ask.db.get_one(Bid, picked.one.id), args)
    return opened(ask, picked.one)
