"""What a dossier's pages change now and then (ADR-097): its deletion, its date, its link, the
kind of a file, its result, the zones to clean; the plan and the versions of its memoir; the
mailbox of the DCE. The model reads one line for each tool."""

import uuid
from collections.abc import Sequence
from typing import Annotated, Any, Literal, get_args

from pydantic import Field, StringConstraints, ValidationError
from sqlalchemy import select

from app.db.models import (
    Bid,
    CompanyReference,
    ConformityItem,
    InboundMail,
    Memoir,
    MemoirSection,
    MemoirSectionRevision,
    Requirement,
)
from app.domain.assistant import long_day
from app.domain.crm import normalize_name
from app.domain.memoir_layout import LABELS, Layout, Template
from app.schemas.assistant import ToolOut
from app.schemas.bids import BidPatch, DceKind, DeadlineTake
from app.schemas.memoir import OutlineIn, OutlineSectionIn
from app.schemas.surfaces import ZonesIn, ZoneUpdateIn
from app.services import (
    bid_facts,
    bids,
    consultation_read,
    crm_contracts,
    dce,
    dce_retrieval,
    inbound_mail,
    memoir_comments,
    memoir_drafting,
    memoir_editing,
    memoir_review,
    missing,
    pricing,
    surfaces,
)
from app.services import memoir as memoir_svc
from app.services.assistant import consent
from app.services.assistant.arguments import WHAT, Arguments, Figure, Text, Words, Yes
from app.services.assistant.asker import Asker
from app.services.assistant.clients import misspelled
from app.services.assistant.dossier import (
    KINDS,
    cards_of,
    chapter_screen,
    dossier_of,
    files_of,
    open_chapter,
)
from app.services.assistant.dossier import file_name as short_name
from app.services.assistant.facts import credits_spent, moment, said
from app.services.assistant.records import choose
from app.services.assistant.tender_acts import asks, done_on
from app.services.documents import PARIS

# ---------- the dossier ---------------------------------------------------------------------


class ZoneChange(Arguments):
    room: Words = Field(description="« Classes », « Couloirs »…")
    kind: Words | None = Field(default=None, description="Le type, comme dans « Mes cadences ».")
    m2: Figure | None = Field(default=None, gt=0, le=10**6)
    passes_per_year: Figure | None = Field(default=None, gt=0, le=2000)
    site: Words | None = Field(default=None, description="Le bâtiment.")
    remove: Yes = False


class TenderDetails(Arguments):
    what: Words = Field(description="Le dossier. " + WHAT)
    step: Literal[
        "edit",
        "deadline",
        "link",
        "file_kind",
        "zones",
        "contract",
        "reread",
        "archive",
        "delete",
    ] = Field(
        description="edit : le résultat, le lot, le contact, les adresses ; deadline : choisir "
        "entre deux dates limites ; link : l'adresse de la consultation, pour le robot ; "
        "file_kind : le type d'une pièce du DCE ; zones : les surfaces à nettoyer ; contract : "
        "le contrat d'un dossier gagné ; reread : relire les documents d'une consultation "
        "(crédits) ; archive : le ranger sans rien perdre (put_back le remet) ; delete : le "
        "supprimer définitivement."
    )
    take: DeadlineTake | None = Field(
        default=None, description="dce : la date du DCE ; former : l'ancienne ; current : garder."
    )
    link: Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)] | None = None
    file: Words | None = Field(default=None, description="Le nom de la pièce.")
    kind: DceKind | None = None
    zones: list[ZoneChange] = Field(default_factory=list, max_length=60)
    rank: int | None = Field(default=None, ge=1, le=1000, description="Le classement obtenu.")
    lesson: Text | None = Field(default=None, description="Ce qu'il faut retenir du résultat.")
    lot: Words | None = Field(
        default=None,
        description="Le lot auquel l'entreprise répond, comme dans le DCE ; « Tous les lots ».",
    )
    contact: Words | None = None
    email: Words | None = None
    phone: Words | None = None
    client_address: Text | None = None
    site_address: Text | None = None


def _edit(ask: Asker, bid: Bid, args: TenderDetails) -> ToolOut:
    given = {
        "result_rank": args.rank,
        "result_notes": args.lesson,
        "lot_label": args.lot,
        "contact_name": args.contact,
        "contact_email": args.email,
        "contact_phone": args.phone,
        "client_address": args.client_address,
        "site_address": args.site_address,
    }
    changes = {k: v for k, v in given.items() if v is not None}
    if not changes:
        return asks(ask, bid, "Que faut-il changer dans ce dossier ?")
    try:
        data = BidPatch.model_validate(changes)
    except ValidationError as exc:
        return misspelled(exc)
    return done_on(ask, bids.update_bid(ask.db, ask.user, bid, data), "Dossier mis à jour.")


def _deadline(ask: Asker, bid: Bid, args: TenderDetails) -> ToolOut:
    if args.take is None:
        note = bid_facts.deadline_note(ask.db, bid)
        if note is None:
            return asks(ask, bid, "Quelle date limite, et à quelle heure ?")
        other = moment(note.read or note.former)
        question = f"Laquelle garder : {moment(bid.deadline_at)}, ou {other} ?"
        return asks(ask, bid, question)
    bid = bid_facts.take_deadline(ask.db, ask.user, bid, args.take)
    return done_on(ask, bid, "Date limite choisie.", date_limite=moment(bid.deadline_at))


def _file_kind(ask: Asker, bid: Bid, args: TenderDetails) -> ToolOut:
    found = choose(
        files_of(ask, bid), args.file, lambda f: short_name(f.path), "Quelle pièce du DCE ?"
    )
    if isinstance(found, ToolOut):
        return found
    if args.kind is None:
        kinds = [KINDS[k] for k in get_args(DceKind)]
        return asks(ask, bid, "Quel type de pièce ?", choix=kinds)
    dce.set_kind(ask.db, found, args.kind)
    text = f"« {short_name(found.path)} » est noté : {KINDS[args.kind]}."
    return done_on(ask, bid, text, "dce")


def _zones(ask: Asker, bid: Bid, args: TenderDetails) -> ToolOut:
    """The table of the zones: changed by the name of the room, the others kept."""
    if not args.zones:
        return asks(ask, bid, "Quelles zones, et combien de m² ?")
    shown = pricing.prices_for_bid(ask.db, bid).surfaces.zones
    rows = [ZoneUpdateIn.model_validate(z.model_dump(exclude={"file", "page"})) for z in shown]
    for change in args.zones:
        known = [z for z in rows if normalize_name(z.room) == normalize_name(change.room)]
        if len(known) > 1:
            known = [
                z for z in known if normalize_name(z.site) == normalize_name(change.site or "")
            ]
            if len(known) != 1:
                question = f"« {change.room} » est dans plusieurs bâtiments : lequel ?"
                return asks(ask, bid, question)
        if change.remove:
            if not known:
                return asks(ask, bid, "Quelle zone enlever ?", choix=[z.room for z in rows][:20])
            rows.remove(known[0])
            continue
        given = {
            "site": change.site,
            "kind": change.kind,
            "area": change.m2,
            "passes": change.passes_per_year,
        }
        said_of = {k: v for k, v in given.items() if v is not None}
        if known:
            at = rows.index(known[0])
            rows[at] = ZoneUpdateIn(**known[0].model_dump() | said_of)
        else:
            new = {"id": uuid.uuid4().hex, "room": change.room} | said_of
            rows.append(ZoneUpdateIn.model_validate(new))
    surfaces.update_zones(ask.db, ask.user, bid, ZonesIn(zones=rows))
    out = pricing.prices_for_bid(ask.db, bid).surfaces
    return done_on(
        ask,
        bid,
        "Tableau des zones mis à jour.",
        "prix",
        zones=[f"{z.room} : {z.area or '?'} m²" for z in out.zones][:30],
        surface_totale=f"{out.area} m²",
        cadences_a_donner=out.missing_cadences or None,
    )


def tender_details(ask: Asker, args: TenderDetails) -> ToolOut:
    bid = dossier_of(ask, args.what)
    if isinstance(bid, ToolOut):
        return bid
    if args.step == "edit":
        return _edit(ask, bid, args)
    if args.step == "deadline":
        return _deadline(ask, bid, args)
    if args.step == "link":
        dce_retrieval.set_link(ask.db, ask.user, bid, args.link)
        text = "Adresse de la consultation enregistrée." if args.link else "Adresse enlevée."
        return done_on(ask, bid, text, "dce")
    if args.step == "file_kind":
        return _file_kind(ask, bid, args)
    if args.step == "reread":
        cost = credits_spent(ask, consultation_read.ACTION, spent=False)
        waits = consent.first(
            ask, f"Je relis les documents de « {bid.title} » ({cost}) ?", "reread", bid.id
        )
        if waits is not None:
            return waits
        consultation_read.request_read(ask.db, bid, ask.queue, user_id=ask.user.id, automatic=False)
        spent = credits_spent(ask, consultation_read.ACTION)
        return done_on(ask, bid, "Pilao relit les documents : une minute.", "dce", credits=spent)
    if args.step in ("zones", "contract") and not ask.prices:
        return ToolOut(ok=False, facts={"probleme": "Ce compte ne voit pas les prix."})
    if args.step == "zones":
        return _zones(ask, bid, args)
    if args.step == "contract":
        if not ask.crm:
            return ToolOut(ok=False, facts={"probleme": "Le module CRM n'est pas activé."})
        contract, made = crm_contracts.from_bid(ask.db, ask.user, bid)
        text = "Contrat créé, à compléter." if made else "Son contrat existe déjà."
        facts = said(fait=text, contrat=contract.title)
        return ToolOut(ok=True, facts=facts, open=f"/crm/contrats/{contract.id}")
    if args.step == "archive":
        bids.set_archived(ask.db, ask.user, bid, True)
        facts = {"fait": f"« {bid.title} » est archivé.", "a_savoir": "Il se remet en un clic."}
        return ToolOut(ok=True, facts=facts, open="/dossiers?filtre=archives")
    bids.refuse_if_quote_stays(ask.db, bid)  # before the question: the « oui » would not help
    question = (
        f"Je supprime définitivement le dossier « {bid.title} », avec son DCE, son mémoire et ses "
        "documents ?"
    )
    waits = consent.first(ask, question, "delete_bid", bid.id)
    if waits is not None:
        return waits.model_copy(update={"cards": cards_of(ask, bid)})
    bids.delete_bid(ask.db, ask.user, bid, ask.means.storage)
    return ToolOut(ok=True, facts={"fait": "Dossier supprimé."}, open="/dossiers")


# ---------- the memoir's plan and versions --------------------------------------------------


class MemoirPlan(Arguments):
    what: Words = Field(description="Le dossier. " + WHAT)
    step: Literal[
        "show",
        "add",
        "rename",
        "size",
        "move",
        "remove",
        "references",
        "layout",
        "check",
        "reread",
        "versions",
        "restore",
        "read",
        "right",
        "keep",
    ] = Field(
        description="show ; avant la rédaction : add, rename, size, move, remove un chapitre, "
        "references : celles à citer ; à tout moment : layout : la mise en page du Word et du "
        "PDF ; après : check : vérifier que chaque exigence est "
        "couverte, reread : le faire relire et noter par le correcteur, versions d'un chapitre, restore : en reprendre une ; read : la personne l'a "
        "relu, right : un chiffre ou un nom signalé est juste, keep : garder la dernière "
        "correction."
    )
    chapter: Words | None = Field(
        default=None, description="Le chapitre dont on parle ; sinon, celui qui est ouvert."
    )
    title: Annotated[str, StringConstraints(strip_whitespace=True, max_length=300)] | None = Field(
        default=None, description="Le titre du nouveau chapitre, ou son nouveau titre."
    )
    after: Words | None = Field(default=None, description="Le placer après ce chapitre.")
    first: Yes = Field(default=False, description="true : le placer en premier.")
    words: int | None = Field(default=None, ge=50, le=10_000, description="Sa longueur, en mots.")
    references: list[Words] = Field(
        default_factory=list, max_length=20, description="Les clients de toutes celles à citer."
    )
    version: int | None = Field(default=None, ge=1, description="Le numéro à reprendre.")
    look: Template | None = Field(
        default=None, description="Le modèle. compact : le plus court, si les pages sont comptées."
    )
    cover: bool | None = Field(default=None, description="layout : avec la page de garde.")
    contents: bool | None = Field(default=None, description="layout : avec le sommaire.")
    right: list[Words] = Field(
        default_factory=list, max_length=20, description="Ce que la personne dit juste."
    )


_ORIGINS = {"generated": "rédigée par l'IA", "edited": "corrigée", "restored": "reprise"}


def _chapters(ask: Asker, memoir: Memoir) -> list[MemoirSection]:
    return list(
        ask.db.scalars(
            select(MemoirSection)
            .where(MemoirSection.memoir_id == memoir.id)
            .order_by(MemoirSection.position)
        )
    )


def _chapter(rows: Sequence[MemoirSection], words: str | None) -> MemoirSection | ToolOut:
    return choose(rows, words, lambda s: s.title, "Quel chapitre ?")


def _coverage(ask: Asker, memoir: Memoir) -> dict[str, Any]:
    states = {"pending": "vérification en cours", "stale": "à vérifier de nouveau"}
    if memoir.conformity_status != "ready":
        return said(exigences=states.get(memoir.conformity_status))
    rows = ask.db.execute(
        select(ConformityItem.status, Requirement.text)
        .join(Requirement, Requirement.id == ConformityItem.requirement_id)
        .where(ConformityItem.memoir_id == memoir.id)
        .order_by(Requirement.position)
    ).all()
    counts = {k: sum(status == k for status, _ in rows) for k in ("covered", "partial", "missing")}
    told = f"{counts['covered']} couvertes, {counts['partial']} en partie, {counts['missing']} non"
    weak = [text[:200] for status, text in rows if status != "covered"][:10]
    return said(exigences=told, a_completer=weak or None)


def _reading(ask: Asker, memoir: Memoir) -> dict[str, Any]:
    """What the preparation left to ask the buyer, and what the reader who did not write the
    memoir says of it (ADR-108)."""
    crossings = (memoir.preparation or {}).get("crossings", [])
    questions = [f"{x['subject']} : {x['text']}" for x in crossings if x["action"] == "ask"]
    if not any(s.content_md for s in _chapters(ask, memoir)):
        return said(a_demander_a_l_acheteur=questions or None)
    scores = [
        f"{x['criterion']} : {x['score']:g} sur 10. {x['improve']}"
        for x in (memoir.review or {}).get("scores", [])
        if x["score"] is not None
    ]
    found = memoir_review.findings_of(memoir, _chapters(ask, memoir))
    return said(
        a_demander_a_l_acheteur=questions or None,
        relecture={"pending": "en cours", "stale": "faite avant les dernières corrections"}.get(
            memoir.review_status
        ),
        notes_du_correcteur=scores or None,
        a_corriger=[f"« {x['quotes'][0]['text'][:120]} » : {x['text']}" for x in found[:8]] or None,
    )


def _references(ask: Asker, memoir: Memoir) -> list[CompanyReference]:
    ids = memoir.reference_ids
    rows = ask.db.scalars(select(CompanyReference).where(CompanyReference.id.in_(ids))).all()
    return sorted(rows, key=lambda r: ids.index(r.id))


def _show(ask: Asker, bid: Bid, memoir: Memoir) -> ToolOut:
    plan = [
        said(chapitre=s.title, mots=s.word_budget, exigences=len(s.requirement_refs) or None)
        for s in _chapters(ask, memoir)
    ]
    facts = said(
        dossier=bid.title,
        version=memoir.version,
        plan=plan,
        references=[f"{r.client_name} : {r.title}" for r in _references(ask, memoir)],
        **_coverage(ask, memoir),
        **_reading(ask, memoir),
    )
    return ToolOut(ok=True, facts=facts, open=f"/dossiers/{bid.id}?onglet=memoire")


def _outline(ask: Asker, bid: Bid, memoir: Memoir, args: MemoirPlan) -> ToolOut:
    """One change to the plan, the other chapters kept as they are."""
    rows = _chapters(ask, memoir)
    plan = {
        s.id: OutlineSectionIn(
            id=s.id,
            title=s.title,
            requirement_refs=s.requirement_refs,
            word_budget=s.word_budget,
        )
        for s in rows
    }
    order = [s.id for s in rows]
    if args.step == "add":
        if not args.title:
            return asks(ask, bid, "Quel titre donner à ce chapitre ?")
        target, text = uuid.uuid4(), f"Chapitre ajouté : {args.title}."
        plan[target] = OutlineSectionIn(title=args.title, word_budget=args.words or 400)
        order.append(target)
    else:
        found = _chapter(rows, args.chapter)
        if isinstance(found, ToolOut):
            return found
        target, text = found.id, f"Plan mis à jour : {found.title}."
    if args.step == "remove":
        order.remove(target)
        text = f"Chapitre enlevé du plan : {plan[target].title}."
    elif args.step == "rename":
        if not args.title:
            return asks(ask, bid, "Quel nouveau titre ?")
        plan[target].title = args.title
    elif args.step == "size":
        if args.words is None:
            return asks(ask, bid, "Combien de mots ?")
        plan[target].word_budget = args.words
    elif args.first or args.after:
        order.remove(target)
        at = 0
        if not args.first:
            before = _chapter([s for s in rows if s.id != target], args.after)
            if isinstance(before, ToolOut):
                return before
            at = order.index(before.id) + 1
        order.insert(at, target)
    elif args.step == "move":
        return asks(ask, bid, "Après quel chapitre le placer ?")
    data = OutlineIn(sections=[plan[key] for key in order])
    memoir_svc.update_outline(ask.db, ask.user, memoir, data)
    titles = [plan[key].title for key in order]
    return done_on(ask, bid, text, "memoire", chapitres=titles)


def _cite(ask: Asker, bid: Bid, memoir: Memoir, args: MemoirPlan) -> ToolOut:
    known = ask.db.scalars(select(CompanyReference).order_by(CompanyReference.created_at)).all()
    chosen: list[uuid.UUID] = []
    for words in args.references:
        found = choose(
            known, words, lambda r: f"{r.client_name} : {r.title}", f"« {words} » : laquelle ?"
        )
        if isinstance(found, ToolOut):
            return found
        chosen.append(found.id)
    memoir_svc.update_references(ask.db, ask.user, memoir, chosen)
    cited = [f"{r.client_name} : {r.title}" for r in _references(ask, memoir)]
    text = "Références du mémoire choisies." if cited else "Le mémoire ne cite plus de référence."
    return done_on(ask, bid, text, "memoire", references=cited or None)


def _versions(ask: Asker, bid: Bid, memoir: Memoir, args: MemoirPlan) -> ToolOut:
    section = _chapter(_chapters(ask, memoir), args.chapter)
    if isinstance(section, ToolOut):
        return section
    rows = ask.db.scalars(
        select(MemoirSectionRevision)
        .where(MemoirSectionRevision.section_id == section.id)
        .order_by(MemoirSectionRevision.revision.desc())
        .limit(100)
    ).all()
    told = [
        said(
            version=r.revision,
            origine=_ORIGINS.get(r.origin, r.origin),
            date=moment(r.created_at),
            debut=(r.content_md or "")[:200],
            actuelle="oui" if r.revision == section.revision else None,
        )
        for r in rows[:20]
    ]
    if args.step == "versions":
        facts = {"chapitre": section.title, "versions": told}
        return ToolOut(ok=True, facts=facts, open=chapter_screen(bid, section.id))
    old = next((r for r in rows if r.revision == args.version), None)
    if old is None:
        return asks(ask, bid, "Quelle version reprendre ?", versions=told)
    question = f"Je reprends la version {old.revision} du chapitre « {section.title} » ?"
    waits = consent.first(ask, question, "restore", section.id, old.revision)
    if waits is not None:
        return waits
    memoir_editing.restore_revision(ask.db, ask.user, section, old.id, section.revision)
    out = done_on(ask, bid, f"Version {old.revision} reprise.", "memoire", chapitre=section.title)
    return out.model_copy(update={"open": chapter_screen(bid, section.id)})


def _same(term: str, words: str) -> bool:
    """« 4321 m² » for the figure 4321, « Dupont » for the name Jean Dupont."""
    a, b = set(normalize_name(term).split()), set(normalize_name(words).split())
    return bool(a and b) and (a <= b or b <= a)


def _settle(ask: Asker, bid: Bid, memoir: Memoir, args: MemoirPlan) -> ToolOut:
    """What the person says of a chapter they read (ADR-106)."""
    here = None if args.chapter else open_chapter(ask, bid)
    section = here or _chapter(_chapters(ask, memoir), args.chapter)
    if isinstance(section, ToolOut):
        return section
    if args.step == "read":
        memoir_editing.mark_read(ask.db, ask.user, section, section.revision)
        text = "Chapitre noté comme relu."
    elif args.step == "right":
        asked = [str(f["term"]) for f in section.flags if f.get("type") in memoir_editing.CHECKED]
        terms = [t for t in asked if any(_same(t, w) for w in args.right)]
        if not terms:
            question = "Qu'est-ce qui est juste ?" if asked else "Rien n'y est signalé."
            return asks(ask, bid, question, signales=asked or None)
        memoir_editing.confirm_terms(ask.db, ask.user, section, terms)
        text = f"Noté : {', '.join(f'« {t} »' for t in terms)} est juste."
    else:
        last = next(
            (
                c
                for c in reversed(memoir_comments.comments_of(ask.db, [section.id]))
                if c.outcome == "changed" and not c.undone and not c.kept
            ),
            None,
        )
        if last is None:
            return asks(ask, bid, "Aucune correction à garder dans ce chapitre.")
        memoir_comments.keep_change(ask.db, ask.user, last)
        text = "Correction gardée."
    out = done_on(ask, bid, text, "memoire", chapitre=section.title)
    return out.model_copy(update={"open": chapter_screen(bid, section.id)})


def memoir_plan(ask: Asker, args: MemoirPlan) -> ToolOut:
    bid = dossier_of(ask, args.what)
    if isinstance(bid, ToolOut):
        return bid
    memoir = missing.latest_memoir(ask.db, bid)
    if memoir is None:
        return asks(ask, bid, "Le plan du mémoire n'est pas encore préparé : je le prépare ?")
    if args.step == "show":
        return _show(ask, bid, memoir)
    if args.step in ("versions", "restore"):
        return _versions(ask, bid, memoir, args)
    if args.step in ("read", "right", "keep"):
        return _settle(ask, bid, memoir, args)
    if args.step == "references":
        return _cite(ask, bid, memoir, args)
    if args.step == "check":
        memoir_drafting.request_conformity(ask.db, memoir, ask.queue)
        text = "Pilao vérifie que chaque exigence du DCE est couverte : une minute."
        return done_on(ask, bid, text, "memoire")
    if args.step == "layout":
        old = memoir_svc.layout_of(memoir)
        new = Layout(
            template=args.look or old.template,
            cover=old.cover if args.cover is None else args.cover,
            contents=old.contents if args.contents is None else args.contents,
            requirements=old.requirements,
        )
        memoir_svc.update_layout(ask.db, ask.user, memoir, new)
        text = f"Mise en page : {LABELS[new.template]}. Elle vaut pour le prochain Word ou PDF."
        return done_on(ask, bid, text, "export")
    if args.step == "reread":
        memoir_drafting.request_review(ask.db, memoir, ask.queue)
        text = "Le correcteur relit le mémoire et le note : une minute ou deux."
        return done_on(ask, bid, text, "memoire")
    return _outline(ask, bid, memoir, args)


# ---------- the DCE mailbox (ADR-055) -------------------------------------------------------


class DceMail(Arguments):
    step: Literal["list", "file", "new_dossier", "ignore", "dismiss_notice"] = Field(
        description="list : l'adresse de l'entreprise et les e-mails à classer ; file : ranger "
        "un e-mail dans un dossier ; new_dossier : en faire un dossier ; ignore : l'écarter ; "
        "dismiss_notice : fermer un avis de modification, dans son dossier."
    )
    mail: Words | None = Field(default=None, description="Des mots de l'objet de l'e-mail.")
    tender: Words | None = Field(default=None, description="Le dossier. " + WHAT)
    forgotten: Yes = Field(
        default=False,
        description="true : des pièces oubliées du DCE en cours ; sinon une nouvelle version.",
    )


def _mail(mail: InboundMail) -> dict[str, Any]:
    return said(
        objet=mail.subject,
        de=mail.sender,
        recu=long_day(mail.received_at.astimezone(PARIS).date()),
        pieces=list(mail.attachment_names)[:20] or None,
        liens=len(mail.links) or None,
    )


def dce_mail(ask: Asker, args: DceMail) -> ToolOut:
    if args.step == "list":
        waiting = [_mail(m) for m in inbound_mail.inbox(ask.db)]
        facts = {"adresse": inbound_mail.address(ask.db, ask.org), "a_classer": waiting}
        return ToolOut(ok=True, facts=facts, open="/dossiers")
    bid = dossier_of(ask, args.tender) if args.tender else None
    if isinstance(bid, ToolOut):
        return bid
    if args.step == "dismiss_notice":
        if bid is None:
            return ToolOut(ok=False, facts={"a_demander": "Dans quel dossier ?"})
        notice = choose(
            inbound_mail.notices(ask.db, bid), args.mail, lambda m: m.subject, "Quel avis ?"
        )
        if isinstance(notice, ToolOut):
            return notice
        inbound_mail.dismiss_notice(ask.db, notice.id)
        return done_on(ask, bid, "Avis fermé.", "dce")
    mail = choose(inbound_mail.inbox(ask.db), args.mail, lambda m: m.subject, "Quel e-mail ?")
    if isinstance(mail, ToolOut):
        return mail
    if args.step == "new_dossier":
        made = inbound_mail.bid_from_mail(ask.db, ask.org, ask.user, mail.id, ask.queue)
        return done_on(ask, made, "Dossier créé avec cet e-mail.", "dce")
    if args.step == "ignore":
        question = f"J'écarte l'e-mail « {mail.subject} » et je supprime ses pièces ?"
        waits = consent.first(ask, question, "ignore_mail", mail.id)
        if waits is not None:
            return waits
        inbound_mail.ignore(ask.db, ask.user, mail.id, ask.means.storage)
        return ToolOut(ok=True, facts={"fait": "E-mail écarté."}, open="/dossiers")
    if bid is None:
        suggested = ask.db.get(Bid, mail.suggested_bid_id) if mail.suggested_bid_id else None
        shown = [suggested.title] if suggested else None
        facts = said(a_demander="Dans quel dossier le ranger ?", choix=shown)
        return ToolOut(ok=False, facts=facts)
    mode: Literal["new", "add"] = "add" if args.forgotten else "new"
    inbound_mail.file_mail(ask.db, ask.org, ask.user, mail.id, bid, mode, ask.queue)
    text = "E-mail rangé dans le dossier."
    return done_on(ask, bid, text, "dce", ensuite="lancer l'analyse, au feu vert")
