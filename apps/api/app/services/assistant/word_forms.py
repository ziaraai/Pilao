"""The Word with yellow boxes, by the assistant (ADR-101): the page where it is downloaded, and
once given back filled, what it says, saved after the person's « oui »."""

import re
import uuid

from pydantic import Field

from app.core.errors import ApiError
from app.db.models import AssistantFile, Bid, File
from app.documents.ask_form import MAX_BYTES
from app.documents.ask_form import read as read_word
from app.domain.memoir_checks import marker_key
from app.schemas.ask_form import WordAnswerIn, WordLineIn, WordReadOut, WordSavedOut, WordSaveIn
from app.schemas.assistant import CardOut, ToolOut
from app.services import ask_form as svc
from app.services.assistant import consent, joined
from app.services.assistant.arguments import WHAT, Arguments, Words, Yes
from app.services.assistant.asker import Asker
from app.services.assistant.dossier import cards_of, dossier_of
from app.services.assistant.facts import said
from app.services.assistant.records import ask_for

TOOL = "word_to_fill"
PROFILE = "/profil"
SHOWN = 8  # answers read out before « et 4 autres »
NO_TENDERS = "Ce compte n'a pas les appels d'offres."
WHERE = "Ce Word est pour quel dossier, ou pour votre profil ?"
NOTHING = "Il ne manque rien dans ce dossier : il n'y a rien à faire remplir."
READY = (
    "Le Word est sur cette page : téléchargez-le et envoyez-le à la personne. Une fois rempli, "
    "joignez-le ici ou déposez-le sur la même page."
)


class WordToFill(Arguments):
    what: Words | None = Field(
        default=None,
        description="« profil » : les informations de l'entreprise ; ou le dossier. " + WHAT,
    )
    file: Words | None = Field(
        default=None,
        description="Le Word rendu rempli, par sa référence r-… ; vide : en préparer un.",
    )
    keep: Yes = Field(
        default=False,
        description="true : les réponses d'un dossier servent aussi aux prochains.",
    )


def _profile(what: str) -> bool:
    return bool(re.search(r"\bprofil\b", marker_key(what)))


def word_to_fill(ask: Asker, args: WordToFill) -> ToolOut:
    if args.file is not None:
        found = joined.named(ask, args.file)
        if not found:
            return ask_for("Joignez le Word rempli avec le bouton « + » de la barre.")
        try:
            return answers_of(ask, *found[0], args.what, args.keep)
        except ApiError as exc:
            ask.db.rollback()
            return ToolOut(ok=False, facts={"probleme": exc.message})
    if args.what is None:
        return ask_for(WHERE)
    if _profile(args.what):
        return ToolOut(ok=True, facts={"fait": READY}, open=f"{PROFILE}?word=1")
    if not ask.bids:
        return ToolOut(ok=False, facts={"probleme": NO_TENDERS})
    bid = dossier_of(ask, args.what)
    if isinstance(bid, ToolOut):
        return bid
    if svc.form_of_bid(ask.db, bid, ask.user).empty:
        facts = {"fait": NOTHING, "dossier": bid.title}
        return ToolOut(ok=True, facts=facts, open=_screen(bid), cards=cards_of(ask, bid))
    return ToolOut(
        ok=True,
        facts={"fait": READY, "dossier": bid.title},
        open=f"{_screen(bid)}&word=1",
        cards=cards_of(ask, bid),
    )


def _screen(bid: Bid | None) -> str:
    return f"/dossiers/{bid.id}?onglet=remplir" if bid else PROFILE


def _made_for(ask: Asker, about: str | None, what: str | None) -> Bid | None | ToolOut:
    """The dossier it was made for, None for the profile: the file says it."""
    if what is not None and not _profile(what):
        return dossier_of(ask, what)
    if what is not None or about == svc.PROFILE:
        return None
    try:
        bid = ask.db.get(Bid, uuid.UUID((about or "").removeprefix("pilao:")))
    except ValueError:
        bid = None
    return bid or ToolOut(ok=False, facts={"a_demander": WHERE})


def answers_of(
    ask: Asker, item: AssistantFile, record: File, what: str | None = None, keep: bool = False
) -> ToolOut:
    cards = [joined.card_of(item, record)]
    name = f"« {record.filename} »"
    if item.went_to is not None:
        return ToolOut(ok=True, facts={"fait": f"{name} est déjà rangé."}, cards=cards)
    with ask.means.storage.get(record.storage_key) as fileobj:
        content = fileobj.read(MAX_BYTES + 1)
    bid = _made_for(ask, read_word(content).about, what)
    if isinstance(bid, ToolOut):
        return bid.model_copy(update={"cards": bid.cards or cards})
    if bid is not None and not ask.bids:
        return ToolOut(ok=False, facts={"probleme": NO_TENDERS}, cards=cards)
    read = (
        svc.read_for_profile(ask.db, ask.org, ask.user, content)
        if bid is None
        else svc.read_for_bid(ask.db, bid, ask.user, content)
    )
    left = _left(read)
    if not read.answers and not read.lines:
        text = f"{name} : rien de nouveau à enregistrer. {left}".strip()
        return ToolOut(ok=False, facts={"probleme": text}, cards=cards)
    where = f"le dossier « {bid.title} »" if bid else "votre profil"
    kept = " Les réponses serviront aussi aux prochains dossiers." if keep and bid else ""
    question = f"{name}, pour {where} : {_content(read)}. {left}{kept} J'enregistre ?"
    waits = consent.first(
        ask, question.replace("  ", " "), "word", item.id, bid.id if bid else PROFILE, keep
    )
    if waits is not None:
        return waits.model_copy(update={"cards": cards})
    data = WordSaveIn(
        answers=[WordAnswerIn(key=a.key, answer=a.answer) for a in read.answers],
        lines=[WordLineIn(kind=x.kind, into=x.into, line=x.line) for x in read.lines],
        keep=keep,
    )
    done = (
        svc.save_for_profile(ask.db, ask.org, ask.user, data, ask.means.storage)
        if bid is None
        else svc.save_for_bid(ask.db, ask.org, ask.user, bid, data, ask.means.storage)
    )
    return _saved(ask, item, bid, done, cards)


def _saved(
    ask: Asker, item: AssistantFile, bid: Bid | None, done: WordSavedOut, cards: list[CardOut]
) -> ToolOut:
    failed = " ".join(f"{f.label} : {f.error}" for f in done.failed)
    if not done.answers and not done.lines:
        return ToolOut(ok=False, facts={"probleme": f"Rien n'est enregistré. {failed}"})
    item.went_to, item.went_id = "form", bid.id if bid else None
    ask.db.commit()
    where = f"le dossier « {bid.title} »" if bid else "votre profil"
    text = f"C'est enregistré dans {where} : {_counted(done.answers, done.lines)}."
    edited = f"À relire, chapitres écrits à la main : {', '.join(done.left)}." if done.left else ""
    more = " ".join(filter(None, (f"Pas enregistré : {failed}" if failed else "", edited)))
    return ToolOut(
        ok=True,
        facts=said(fait=text, a_savoir=more),
        open=_screen(bid),
        cards=cards_of(ask, bid) if bid else cards,
    )


# ---------- said ----------------------------------------------------------------------------------------


def _counted(answers: int, lines: int) -> str:
    words = [f"{answers} réponse{'s' if answers > 1 else ''}"] if answers else []
    words += [f"{lines} ligne{'s' if lines > 1 else ''} du profil"] if lines else []
    return " et ".join(words)


def _content(read: WordReadOut) -> str:
    """What would be written, the former answer beside a new one."""
    said_ = [
        f"{a.label} : {a.answer}" + (f" (au lieu de « {a.current} »)" if a.current else "")
        for a in read.answers
    ]
    said_ += [x.name + (" (complété)" if x.into else "") for x in read.lines]
    more = len(said_) - SHOWN
    shown = " ; ".join(said_[:SHOWN]) + (f" ; et {more} autres" if more > 0 else "")
    return f"{_counted(len(read.answers), len(read.lines))} ({shown})"


def _left(read: WordReadOut) -> str:
    """What will not be written, and why."""
    wrong = [f"{e.where} ({e.error})" for e in read.errors]
    wrong += [f"« {u.answer} » (question non reconnue)" for u in read.unknown[:SHOWN]]
    return f"À corriger, pas enregistré : {' ; '.join(wrong)}." if wrong else ""
