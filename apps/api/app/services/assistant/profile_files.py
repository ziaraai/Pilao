"""The photo of a machine, a safety sheet or a CV given to the assistant (ADR-101): read in the
background like in the profile, told, then written after the person's « oui »: a new line, or the
one the company already has, completed. What the person corrects first wins over the file."""

import json
from datetime import date
from typing import Any, Literal

from fastapi.exceptions import RequestValidationError
from pydantic import Field
from sqlalchemy import select

from app.core.errors import ApiError
from app.db.models import AssistantEntry, AssistantFile, File, ProfileRead
from app.domain.assistant import ref_of, written_day
from app.domain.memoir_checks import marker_key
from app.domain.quick_read import Kind
from app.schemas.assistant import CardOut, ToolOut
from app.schemas.profile_read import ProfileReadOut, ProfileReadSaveIn
from app.services import profile_lines
from app.services import profile_reads as svc
from app.services.assistant import consent, joined
from app.services.assistant.arguments import Arguments, Words, Yes
from app.services.assistant.asker import Asker
from app.services.assistant.facts import said
from app.services.assistant.records import ask_for
from app.services.means_import import EQUIPMENT, PEOPLE, PRODUCTS
from app.services.sheet_import import friendly

TOOL = "line_from_file"
OF_THE_FILE = "fichier"  # in the facts: which file was talked about
SCREEN = "/profil?onglet=moyens"
_ONCE = {"file", "drop", "read_again"}  # said for one call, never remembered

WHICH = "C'est une machine, un produit d'entretien, ou le CV d'une personne ?"
ROLE = "Quel est son rôle : responsable de chantier, suppléant ou chef d'équipe ?"
AGREEMENT = "Son nom ne sera donné à un acheteur qu'une fois son accord noté."
NAMELESS: dict[Kind, str] = {
    "equipment": "Quelle machine est-ce ?",
    "product": "Comment s'appelle ce produit ?",
    "person": "Comment s'appelle cette personne ?",
}
_WHERE: dict[Kind, str] = {
    "equipment": "vos machines",
    "product": "vos produits",
    "person": "votre encadrement",
}
_SHEETS: dict[Kind, Any] = {"equipment": EQUIPMENT, "product": PRODUCTS, "person": PEOPLE}


class LineFromFile(Arguments):
    file: Words | None = Field(
        default=None, description="Sa référence r-…, ou son nom. Vide : le dernier joint."
    )
    line: Literal["equipment", "product", "person"] | None = Field(
        default=None, description="Une machine, un produit d'entretien, une personne."
    )
    name: Words | None = Field(default=None, description="Si la personne le corrige.")
    count: int | None = Field(default=None, ge=1, le=100_000, description="Combien de machines.")
    brand: Words | None = None
    model: Words | None = Field(default=None, description="Le modèle, ou la référence du produit.")
    noise_db: int | None = Field(default=None, ge=0, le=140)
    usage: Words | None = Field(default=None, description="À quoi sert le produit.")
    standard: Words | None = Field(default=None, description="Sa norme, son écolabel.")
    role: Literal["site_manager", "deputy", "team_leader", "other"] | None = Field(
        default=None,
        description="site_manager : responsable de chantier ; deputy : suppléant ; team_leader : "
        "chef d'équipe.",
    )
    job_title: Words | None = None
    years_total: int | None = Field(default=None, ge=0, le=70, description="Son expérience.")
    years_company: int | None = Field(default=None, ge=0, le=70, description="Dont ici.")
    read_again: Yes = False
    drop: Yes = Field(default=False, description="true : la personne n'en veut pas.")


def line_from_file(ask: Asker, args: LineFromFile) -> ToolOut:
    found = joined.named(ask, args.file)
    if not found:
        return ask_for("Joignez la photo ou le fichier avec le bouton « + » de la barre.")
    if len(found) > 1:
        names = [{"ref": ref_of(item.id), "nom": record.filename} for item, record in found]
        return ask_for("Plusieurs fichiers : demandez lequel.", choix=names)
    try:
        return line_of(ask, *found[0], args)
    except ApiError as exc:
        ask.db.rollback()
        return ToolOut(ok=False, facts={"probleme": exc.message})


def once_read(ask: Asker, work: Any, args: dict[str, Any]) -> dict[str, Any]:
    """The same order for the file whose reading is over."""
    return {k: v for k, v in args.items() if k not in _ONCE} | {"file": ref_of(work)}


def line_of(ask: Asker, item: AssistantFile, record: File, args: LineFromFile) -> ToolOut:
    out = _line_of(ask, item, record, args)
    return out.model_copy(update={"facts": {OF_THE_FILE: ref_of(item.id)} | out.facts})


def _line_of(ask: Asker, item: AssistantFile, record: File, args: LineFromFile) -> ToolOut:
    cards = [joined.card_of(item, record)]
    name = f"« {record.filename} »"
    if item.went_to is None:
        if args.drop:
            return ToolOut(ok=True, facts={"fait": joined.drop(ask, record)})
        if args.line is None:
            return ToolOut(ok=False, facts={"a_demander": f"{name} : {WHICH}"}, cards=cards)
        item.went_to, item.went_id = "profile", item.id
        read = svc.start_stored(ask.db, ask.user, record, item.id, args.line, ask.queue)
    else:
        known = ask.db.get(ProfileRead, item.went_id) if item.went_to == "profile" else None
        if known is None:
            return ToolOut(ok=True, facts={"fait": f"{name} est déjà rangé."}, cards=cards)
        read = known
        if read.status != "reading" and (args.read_again or args.line not in (None, read.kind)):
            svc.read_again(ask.db, ask.user, read.id, ask.queue, args.line)
    if _being_read(ask, read):
        text = f"Je lis {name} : je vous dis ici ce que j'y trouve."
        return ToolOut(ok=True, facts={"fait": text}, cards=cards, follows=[read.id])
    if args.drop:
        svc.drop(ask.db, ask.user, read.id, ask.means.storage)
        text = f"{name} est supprimé, rien n'est enregistré."
        return ToolOut(ok=True, facts={"fait": text})
    if read.status == "error":
        text = f"Je n'ai pas pu lire {name}. {read.error}"
        return ToolOut(ok=False, facts={"probleme": text}, cards=cards)
    return _told(ask, read, item, _asked(ask, item, args), cards)


def _being_read(ask: Asker, read: ProfileRead) -> bool:
    """Its row is held until this call is in the journal: the worker, which writes there that the
    reading is over, then finds who waits for it."""
    if read.status == "reading":
        ask.db.refresh(read, with_for_update=True)
        if read.status == "reading":
            return True
        ask.db.commit()  # over meanwhile: nothing to hold
    return False


def _asked(ask: Asker, item: AssistantFile, args: LineFromFile) -> LineFromFile:
    """All the person said of this file, the last word on each point."""
    whole: dict[str, Any] = {}
    if ask.talk is not None:
        earlier = ask.db.scalars(
            select(AssistantEntry)
            .where(
                AssistantEntry.conversation_id == ask.talk.id,
                AssistantEntry.tool == TOOL,
                AssistantEntry.facts[OF_THE_FILE].astext == ref_of(item.id),
            )
            .order_by(AssistantEntry.seq)
        )
        for entry in earlier:
            whole |= _words(LineFromFile.model_validate(entry.args or {}))
    return LineFromFile.model_validate(whole | _words(args))


def _words(args: LineFromFile) -> dict[str, Any]:
    return args.model_dump(exclude_none=True, exclude=_ONCE)


# ---------- read: told, then written after a yes ----------------------------------------------------


def _told(
    ask: Asker, read: ProfileRead, item: AssistantFile, wanted: LineFromFile, cards: list[CardOut]
) -> ToolOut:
    kind: Kind = read.kind  # type: ignore[assignment]
    seen = svc.read_out(ask.db, read)
    fields = profile_lines.MODELS[kind][1].model_fields
    corrected = {
        ("quantity" if k == "count" else k): v
        for k, v in _words(wanted).items()
        if ("quantity" if k == "count" else k) in fields
    }
    about = f"J'ai lu « {seen.filename} » : "
    values = (seen.same.values if seen.same else seen.values) | corrected
    if not values.get("name"):
        return ToolOut(ok=False, facts={"a_demander": about + NAMELESS[kind]}, cards=cards)
    what = described(kind, values)
    answer = {"si_repondu": f"appelez {TOOL} avec file = {ref_of(item.id)} et la réponse"}
    if kind == "person" and not values.get("role"):
        text = f"{about}{what}. {ROLE}"
        return ToolOut(ok=False, facts={"a_demander": text, **answer}, cards=cards)
    question = _question(ask, seen, kind, values, corrected, about, what)
    if question is None:
        svc.drop(ask.db, ask.user, read.id, ask.means.storage)
        text = f"{what} : c'est déjà dans votre profil, il n'y a rien à ajouter."
        return ToolOut(ok=True, facts={"fait": text}, open=SCREEN)
    into = seen.same.id if seen.same else None
    waits = consent.first(
        ask, question, "line", read.id, into, json.dumps(values, sort_keys=True, default=str)
    )
    if waits is not None:
        fix = f"appelez {TOOL} avec file = {ref_of(item.id)} et ce que la personne corrige"
        facts = waits.facts | {"si_correction": fix}
        return waits.model_copy(update={"facts": facts, "cards": cards})
    try:
        data = ProfileReadSaveIn(line=values, into=into)
        svc.save(ask.db, ask.org, ask.user, read.id, data, ask.means.storage)
    except RequestValidationError as exc:
        ask.db.rollback()
        return ask_for(f"{about}{friendly(exc, _SHEETS[kind])}. Quelle est la bonne valeur ?")
    done = "C'est complété" if into else f"C'est ajouté à {_WHERE[kind]}"
    later = AGREEMENT if kind == "person" and not values.get("agreed") else None
    return ToolOut(ok=True, facts=said(fait=f"{done} : {what}.", a_savoir=later), open=SCREEN)


def _question(
    ask: Asker,
    seen: ProfileReadOut,
    kind: Kind,
    values: dict[str, Any],
    corrected: dict[str, Any],
    about: str,
    what: str,
) -> str | None:
    """What would be written, word for word; None when the profile already says it all."""
    same = seen.same
    notes = [n.text for n in (same or seen).notes if n.on not in corrected]
    checks = " ".join(dict.fromkeys(notes))
    if same is None:
        named = f" {AGREEMENT}" if kind == "person" else ""
        return f"{about}{what}. {checks}{named} Je l'ajoute à {_WHERE[kind]} ?".replace("  ", " ")
    line = ask.db.get_one(profile_lines.MODELS[kind][0], same.id)
    more = [
        _told_as(field, value)
        for field, value in values.items()
        if value not in (None, "", []) and str(getattr(line, field)) != str(value)
    ]
    if not more:
        return None
    where = "votre stock" if same.in_stock else "votre profil"
    return (
        f"{about}{same.name}, déjà dans {where}. {checks} Je complète sa ligne avec : "
        f"{', '.join(more)} ?"
    ).replace("  ", " ")


_FIELDS = {
    "category": "type",
    "brand": "marque",
    "model": "modèle",
    "usage": "usage",
    "standard": "norme",
    "job_title": "poste",
    "diplomas": "formations",
    "worksites": "chantiers",
    "name": "nom",
}


def _told_as(field: str, value: Any) -> str:
    match field:
        case "noise_db":
            return f"bruit {value} dB(A)"
        case "quantity":
            return f"quantité {value}"
        case "years_total":
            return f"{value} ans d'expérience"
        case "years_company":
            return f"dont {value} dans l'entreprise"
        case "sheet_date":
            return f"fiche du {written_day(date.fromisoformat(str(value)))}"
        case "role":
            return "son rôle"
        case "cv_file_id":
            return "le CV joint"
        case "spec_file_id" | "sheet_file_id":
            return "la fiche jointe"
    return f"{_FIELDS.get(field, field)} {value}"


def described(kind: Kind, values: dict[str, Any]) -> str:
    """« Autolaveuse Nilfisk SC351, bruit 66 dB(A) »."""
    head = str(values["name"])
    if kind != "person":
        for word in (values.get("brand"), values.get("model")):
            if word and marker_key(str(word)) not in marker_key(head):
                head += f" {word}"
    shown = ["usage", "standard", "noise_db", "sheet_date"]
    if kind == "person":
        head += f", {values['job_title']}" if values.get("job_title") else ""
        shown = ["years_total", "years_company", "diplomas"]
    elif (values.get("quantity") or 1) > 1:
        shown = ["quantity", *shown]
    return ", ".join([head, *(_told_as(f, values[f]) for f in shown if values.get(f))])
