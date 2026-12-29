"""Where the files given to the assistant go (ADR-085): the coffre-fort, a dossier, the
library, the quotes; or nowhere, only read. The person's words decide, else what the file looks
like, else they are asked. A paper of the coffre-fort is confirmed by the person (CA2): Pilao
reads its dates, then asks."""

import uuid
from collections.abc import Callable
from typing import Any

from pydantic import ValidationError
from sqlalchemy import select

from app.core.errors import ApiError
from app.db.models import AssistantFile, Bid, ComplianceDocument, DceVersion, File
from app.documents.pages import PageText, quick_pages
from app.documents.render import Busy
from app.domain.assistant import ref_of, written_day
from app.domain.page_search import search
from app.domain.vault import DATE_REQUIRED
from app.exports.dc_forms import PROOF_LABELS
from app.schemas.assistant import CardOut, ToolOut
from app.schemas.vault import ConfirmIn
from app.services import dce, knowledge, vault
from app.services.assistant import arguments as arg
from app.services.assistant import consent, joined, profile_files, quote_files, word_forms
from app.services.assistant.asker import Asker
from app.services.assistant.dossier import cards_of, dossier_of
from app.services.assistant.facts import said
from app.services.assistant.records import on_screen

TOOL = "place_files"
TAKEN = "fichiers"  # in the facts: which files were talked about
NONE_GIVEN = "Joignez le fichier avec le bouton « + » de la barre."
NO_TENDERS = "Ce compte n'a pas les appels d'offres : ni coffre-fort, ni dossier, ni mémoire."
_WHERE = {
    "quote": "dans les devis",
    "vault": "au coffre-fort",
    "tender": "dans un dossier",
    "library": "dans les documents de l'entreprise",
    "profile": "dans le profil",
    "form": "dans les réponses",
}
BUSY = "D'autres fichiers sont en cours d'ouverture : redemandez dans un instant."
READ_CHARS = 6000
READ_PAGES = 300
EXTRACTS = 6

_Given = tuple[AssistantFile, File]


def taken(out: ToolOut) -> list[str]:
    """The files a tool dealt with, by their references."""
    one = out.facts.get(quote_files.OF_THE_FILE)
    return [str(r) for r in out.facts.get(TAKEN, [])] + ([str(one)] if one else [])


# ---------- the tool -----------------------------------------------------------------------


def _chosen(ask: Asker, words: list[str]) -> list[_Given]:
    found: dict[uuid.UUID, _Given] = {}
    wanted: list[str | None] = [*words] or [None]
    for one in wanted:
        for given in joined.named(ask, one):
            found[given[0].id] = given
    return list(found.values())


def place_files(ask: Asker, args: arg.FilesToPlace) -> ToolOut:
    files = _chosen(ask, args.files)
    if not files:
        return ToolOut(ok=False, facts={"a_demander": NONE_GIVEN})
    groups: dict[str | None, list[_Given]] = {}
    for item, record in files:
        place = item.went_to or args.place or joined.looks(item, record).place
        groups.setdefault(place, []).append((item, record))
    outs = [_group(ask, place, some, args) for place, some in groups.items()]
    return _together(outs, [ref_of(item.id) for item, _ in files])


def _group(ask: Asker, place: str | None, files: list[_Given], args: arg.FilesToPlace) -> ToolOut:
    cards = [joined.card_of(*g) for g in files]
    placed = [g for g in files if g[0].went_to]
    try:
        if args.drop and not placed:
            return ToolOut(ok=True, facts={"fait": " ".join(joined.drop(ask, r) for _, r in files)})
        if place == "quote":
            return _quotes(ask, files)
        if place is None:
            return ToolOut(ok=False, facts={"a_demander": _what_to_do(ask, files)}, cards=cards)
        if not ask.bids and place not in ("profile", "form"):
            return ToolOut(ok=False, facts={"probleme": NO_TENDERS}, cards=cards)
        if placed and place not in ("vault", "profile"):
            text = f"{_names(placed)} : déjà rangé {_WHERE[place]}."
            return ToolOut(ok=True, facts={"fait": text}, cards=cards)
        return _TO[place](ask, files, args)
    except ApiError as exc:
        ask.db.rollback()
        return ToolOut(ok=False, facts={"probleme": exc.message}, cards=cards)


def _together(outs: list[ToolOut], refs: list[str]) -> ToolOut:
    """What became of each group, told in one go."""
    if len(outs) == 1:
        out = outs[0]
        return out.model_copy(update={"facts": out.facts | {TAKEN: refs}})
    facts: dict[str, Any] = {}
    for key in ("fait", "a_demander", "probleme", "credits", "a_savoir"):
        words = [str(o.facts[key]) for o in outs if o.facts.get(key)]
        if words:
            facts[key] = " ".join(words)
    done = [o for o in outs if o.ok]
    return ToolOut(
        ok=len(done) == len(outs),
        facts=facts | {TAKEN: refs},
        open=next((o.open for o in done if o.open), None),
        cards=[c for o in outs for c in o.cards],
        follows=[w for o in outs for w in o.follows],
    )


def _names(files: list[_Given]) -> str:
    return ", ".join(f"« {record.filename} »" for _, record in files)


def _what_to_do(ask: Asker, files: list[_Given]) -> str:
    """What this account can do of files nobody recognizes."""
    one = len(files) == 1
    it, them = ("le", "l'") if one else ("les", "les ")
    ways = [f"{it} lire et vous dire ce qu'il y a dedans"]
    if ask.crm and ask.prices:
        ways.append(f"{them}enregistrer comme devis")
    if ask.bids:
        ways += [
            f"{them}ajouter à un dossier",
            f"{it} garder au coffre-fort",
            f"{it} lire pour remplir le profil",
        ]
    choice = f"{', '.join(ways[:-1])}, ou {ways[-1]}" if len(ways) > 1 else ways[0]
    return f"Que faire de {_names(files)} : {choice} ?"


def _went(files: list[_Given], place: str, to: uuid.UUID) -> None:
    for item, _ in files:
        item.went_to, item.went_id = place, to


# ---------- a quote ------------------------------------------------------------------------


def _quotes(ask: Asker, files: list[_Given]) -> ToolOut:
    if not (ask.crm and ask.prices):
        return ToolOut(ok=False, facts={"probleme": quote_files.CLOSED})
    outs = [quote_files.import_quote(ask, arg.QuoteFile(file=ref_of(item.id))) for item, _ in files]
    return _together(outs, [])


# ---------- the coffre-fort ----------------------------------------------------------------


def _to_vault(ask: Asker, files: list[_Given], args: arg.FilesToPlace) -> ToolOut:
    outs = []
    for item, record in files:
        if item.went_to is None:
            guess = joined.looks(item, record)
            kind = args.kind or (guess.kind if guess.place == "vault" else None)
            doc = vault.add_stored(ask.db, record, kind, ask.queue)
            _went([(item, record)], "vault", doc.id)
            ask.db.commit()
        else:
            known = ask.db.get(ComplianceDocument, item.went_id)
            if known is None:
                gone = f"« {record.filename} » n'est plus au coffre-fort."
                outs.append(ToolOut(ok=False, facts={"probleme": gone}))
                continue
            doc = known
        outs.append(_paper(ask, item, record, doc, args if len(files) == 1 else None))
    return _together(outs, [])


def _paper(
    ask: Asker,
    item: AssistantFile,
    record: File,
    doc: ComplianceDocument,
    args: arg.FilesToPlace | None,
) -> ToolOut:
    """Being read, then its dates wait for the person's yes."""
    # held until this call is in the journal: the worker then finds who waits for its end
    ask.db.refresh(doc, with_for_update=True)
    cards = [joined.card_of(item, record)]
    if doc.reading_status in ("pending", "reading"):
        text = f"« {record.filename} » est au coffre-fort : je lis ses dates."
        return ToolOut(
            ok=True, facts={"fait": text}, open="/coffre-fort", cards=cards, follows=[doc.id]
        )
    given = args or arg.FilesToPlace()
    kind = given.kind or doc.kind
    name = PROOF_LABELS.get(kind, kind) if kind != "other" else f"« {record.filename} »"
    if doc.confirmed_at is not None and given.valid_until in (None, doc.valid_until):
        ask.db.commit()
        until = f", valable jusqu'au {written_day(doc.valid_until)}" if doc.valid_until else ""
        text = f"{name} est déjà enregistré au coffre-fort{until}."
        return ToolOut(ok=True, facts={"fait": text}, open="/coffre-fort", cards=cards)
    issued = given.issued_on or doc.issued_at
    until_day = given.valid_until or doc.valid_until
    if kind in DATE_REQUIRED and until_day is None:
        sorry = f"{doc.reading_error} " if doc.reading_error else ""
        text = f"{sorry}{name} : je n'ai pas lu sa fin de validité. Jusqu'à quelle date ?"
        return ToolOut(ok=False, facts={"a_demander": text}, cards=cards)
    try:
        data = ConfirmIn(
            kind=kind,
            issuer=doc.issuer,
            siren_on_document=doc.siren_on_document,
            issued_at=issued,
            valid_until=until_day,
        )
    except ValidationError:
        text = f"{name} : sa fin de validité précède sa date. Quelles sont les bonnes dates ?"
        return ToolOut(ok=False, facts={"a_demander": text}, cards=cards)
    dates = [f"du {written_day(issued)}"] if issued else []
    dates += [f"valable jusqu'au {written_day(until_day)}"] if until_day else []
    warnings = " ".join(vault.to_out(doc, ask.org, ask.today).alerts)
    question = " ".join(
        filter(None, (f"{', '.join([name, *dates])}.", warnings, "J'enregistre ainsi ?"))
    )
    waits = consent.first(ask, question, "vault", doc.id, kind, issued, until_day)
    if waits is not None:
        return waits.model_copy(update={"cards": cards})
    vault.confirm(ask.db, ask.org, ask.user, doc, data)
    after = vault.to_out(doc, ask.org, ask.today)
    text = f"C'est enregistré au coffre-fort : {', '.join([name, *dates])}."
    return ToolOut(
        ok=True,
        facts=said(fait=text, a_savoir=" ".join(after.alerts) or None),
        open="/coffre-fort",
        cards=cards,
    )


# ---------- a dossier ----------------------------------------------------------------------


def _to_dossier(ask: Asker, files: list[_Given], args: arg.FilesToPlace) -> ToolOut:
    many = len(files) > 1
    if args.what is None:
        return _which_dossier(ask, files)
    bid = dossier_of(ask, args.what)
    if isinstance(bid, ToolOut):
        return bid
    records = [record for _, record in files]
    known = ask.db.scalars(select(DceVersion.id).where(DceVersion.bid_id == bid.id)).first()
    if known is not None and not args.new_version:
        version = dce.add_stored_files(ask.db, bid, records, [], ask.queue)
    else:
        version = dce.version_from_files(
            ask.db, ask.org, ask.user, bid, records, [], ask.queue, origin="deposit"
        )
    _went(files, "tender", version.id)
    ask.db.commit()
    ask.db.refresh(version, with_for_update=True)  # held until the journal: see _paper
    what = f"{len(files)} fichiers ajoutés" if many else f"« {records[0].filename} » est ajouté"
    if version.status == "error":  # the queue is down
        raise ApiError(503, "queue_unavailable", version.error or "")
    return ToolOut(
        ok=True,
        facts={"fait": f"{what} au dossier « {bid.title} » : je lis.", "dossier": bid.title},
        open=f"/dossiers/{bid.id}?onglet=dce",
        cards=cards_of(ask, bid),
        follows=[version.id],
    )


def _which_dossier(ask: Asker, files: list[_Given]) -> ToolOut:
    """Nobody said where: the dossier on the screen is only proposed."""
    names = _names(files)
    screen = on_screen(ask)
    bid = ask.db.get(Bid, uuid.UUID(screen[1])) if screen and screen[0] == "bid" else None
    if bid is None:
        text = f"Dans quel dossier ranger {names} ? Je peux aussi en créer un."
        return ToolOut(
            ok=False, facts={"a_demander": text}, cards=[joined.card_of(*g) for g in files]
        )
    return ToolOut(
        ok=False,
        facts={
            "a_demander": f"J'ajoute {names} au dossier « {bid.title} » ?",
            "si_oui": f"rappelez place_files avec what = {ref_of(bid.id)}",
        },
        cards=cards_of(ask, bid),
    )


# ---------- the library --------------------------------------------------------------------


def _to_library(ask: Asker, files: list[_Given], args: arg.FilesToPlace) -> ToolOut:
    for item, record in files:
        guess = joined.looks(item, record)
        kind = guess.kind if guess.place == "library" and guess.kind else "other"
        doc = knowledge.add_stored(ask.db, record, kind, None, ask.queue)
        _went([(item, record)], "library", doc.id)
        ask.db.commit()
    text = f"{_names(files)} : gardé dans vos documents, vos prochains mémoires s'en serviront."
    return ToolOut(
        ok=True,
        facts={"fait": text},
        open="/documents",
        cards=[joined.card_of(*g) for g in files],
    )


# ---------- the profile (ADR-101) ----------------------------------------------------------


def _to_profile(ask: Asker, files: list[_Given], args: arg.FilesToPlace) -> ToolOut:
    outs = []
    for item, record in files:
        guess = joined.looks(item, record)
        seen = guess.kind if guess.place == "profile" and item.went_to is None else None
        line = args.line or seen
        wanted = profile_files.LineFromFile(file=ref_of(item.id), line=line)
        outs.append(profile_files.line_of(ask, item, record, wanted))
    return _together(outs, [])


def _to_answers(ask: Asker, files: list[_Given], args: arg.FilesToPlace) -> ToolOut:
    outs = [word_forms.answers_of(ask, item, record, args.what) for item, record in files]
    return _together(outs, [])


_TO: dict[str, Callable[[Asker, list[_Given], arg.FilesToPlace], ToolOut]] = {
    "vault": _to_vault,
    "tender": _to_dossier,
    "library": _to_library,
    "profile": _to_profile,
    "form": _to_answers,
}


def once_read(ask: Asker, work: uuid.UUID, args: dict[str, Any]) -> dict[str, Any]:
    """The same order for the file whose reading is over (``work``)."""
    item = ask.db.scalars(select(AssistantFile).where(AssistantFile.went_id == work)).first()
    if item is None:
        return args
    said_of_it = {
        k: v for k, v in args.items() if k in ("kind", "line", "issued_on", "valid_until")
    }
    return (said_of_it if len(args.get("files") or []) < 2 else {}) | {"files": [ref_of(item.id)]}


# ---------- only read ----------------------------------------------------------------------


def _pages(ask: Asker, record: File) -> list[PageText]:
    try:
        with ask.means.storage.get(record.storage_key) as fileobj:
            return quick_pages(fileobj, record.mime, joined.quick_ocr(), 3, READ_PAGES)
    except Busy:
        raise ApiError(503, "busy", BUSY) from None


def one_file(ask: Asker, words: str | None) -> _Given | ToolOut:
    """The file of these words; else the question to ask."""
    found = joined.named(ask, words)
    if not found:
        return ToolOut(ok=False, facts={"a_demander": NONE_GIVEN})
    if len(found) > 1:
        cards: list[CardOut] = [joined.card_of(*g) for g in found]
        names = [{"ref": ref_of(item.id), "nom": record.filename} for item, record in found]
        facts = {"a_demander": "Plusieurs fichiers : demandez lequel.", "choix": names}
        return ToolOut(ok=False, facts=facts, cards=cards)
    return found[0]


def text_of(ask: Asker, record: File, limit: int) -> str:
    """What a file says, from its beginning."""
    return "\n\n".join(p.text.strip() for p in _pages(ask, record)).strip()[:limit]


def read_file(ask: Asker, args: arg.FileToRead) -> ToolOut:
    given = one_file(ask, args.file)
    if isinstance(given, ToolOut):
        return given
    item, record = given
    pages = _pages(ask, record)
    page = None
    if args.words:
        passages = search(((record.filename, p.page, p.text) for p in pages), args.words, EXTRACTS)
        texts = [{"ou": f"page {p.page}", "texte": p.text} for p in passages]
        page = passages[0].page if passages else None
    else:
        texts, left = [], READ_CHARS
        for p in pages:
            if left <= 0:
                break
            texts.append({"ou": f"page {p.page}", "texte": p.text[:left]})
            left -= len(p.text)
    nothing = "Rien de lisible dans ce fichier." if not pages else "Ces mots n'y sont pas."
    return ToolOut(
        ok=True,
        facts=said(
            fichier_lu=record.filename,
            pages=len(pages) or None,
            extraits=texts or None,
            rien_trouve=None if texts else nothing,
            **{TAKEN: [ref_of(item.id)]},
        ),
        open=f"/fichier/{record.id}" + (f"?page={page}" if page else ""),
        cards=[joined.card_of(item, record)],
    )
