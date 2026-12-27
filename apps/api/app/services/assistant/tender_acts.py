"""What the person orders on a tender (ADR-077): its state, its dates, its DCE, the memoir, the
documents, what is missing, the notices. The same services, credits and refusals as the screens;
what takes minutes is told in the conversation once it is over. Pilao never submits an offer."""

from collections.abc import Callable, Sequence
from datetime import date, datetime, time
from time import monotonic, sleep
from typing import Any
from urllib.parse import urlencode

from sqlalchemy import select

from app.core.errors import ApiError
from app.db.models import (
    Bid,
    DceFile,
    DceVersion,
    File,
    GeneratedDocument,
    Memoir,
    MemoirSection,
    Tender,
    TenderMatch,
)
from app.domain.assistant import euros, long_day, said_words
from app.domain.commitment import act_lot, lots_in
from app.domain.crm import matches, normalize_name
from app.domain.crm_billing import round_cents
from app.exports.dc_forms import FORMS
from app.modules import has_module
from app.schemas.assistant import CardOut, ToolOut
from app.schemas.bids import BidIn, BidPatch
from app.schemas.past_awards import PastAwardOut, PastAwardsOut
from app.services import bids as bids_svc
from app.services import (
    commitment,
    credits,
    dce_retrieval,
    dce_share,
    documents,
    exports,
    memoir_drafting,
    missing,
    tenders,
)
from app.services import memoir as memoir_svc
from app.services import past_award_searches as searches
from app.services.assistant import arguments as arg
from app.services.assistant import consent, gaps
from app.services.assistant.asker import Asker
from app.services.assistant.dossier import (
    cards_of,
    chapters_named,
    chapters_of,
    dossier_of,
    file_name,
)
from app.services.assistant.facts import credits_spent, moment, said
from app.services.crm_clients import BID_NAMES
from app.services.documents import PARIS

WAIT_SECONDS = 8.0  # for the public lists, in the answer itself
BY_VOICE = "Écartée avec l'assistant"
NEVER_SUBMITS = "Pilao ne dépose jamais l'offre : elle se dépose sur la plateforme de l'acheteur."
_HOUR = "Date limite : à quelle heure ?"
_FILES = {"pdf": "PDF", "word": "Word", "zip": "ZIP du dossier", "frame": "cadre de l'acheteur"}


def _screen(bid: Bid, step: str | None = None) -> str:
    return f"/dossiers/{bid.id}" + (f"?onglet={step}" if step else "")


def done_on(
    ask: Asker, bid: Bid, text: str, step: str | None = None, follows: Any = None, **facts: Any
) -> ToolOut:
    return ToolOut(
        ok=True,
        facts=said(fait=text, dossier=bid.title, **facts),
        open=_screen(bid, step),
        cards=cards_of(ask, bid),
        follows=[follows] if follows else [],
    )


def asks(ask: Asker, bid: Bid | None, question: str, **facts: Any) -> ToolOut:
    cards = cards_of(ask, bid) if bid else []
    return ToolOut(ok=False, facts=said(a_demander=question, **facts), cards=cards)


def _limit(day: date, hour: time) -> datetime:
    return datetime.combine(day, hour, PARIS)


# ---------- the dossier itself -------------------------------------------------------------


def new_tender(ask: Asker, args: arg.NewTender) -> ToolOut:
    if args.day is not None and args.time is None:
        return asks(ask, None, _HOUR)
    title = normalize_name(args.title)
    for known in ask.db.scalars(select(Bid).where(Bid.status.in_(("to_review", "in_progress")))):
        if normalize_name(known.title) == title:
            return done_on(ask, known, "Ce dossier existe déjà : rien n'est créé.")
    limit = _limit(args.day, args.time) if args.day and args.time else None
    bid = bids_svc.create_bid(
        ask.db,
        ask.user,
        BidIn(
            kind="consultation" if args.consultation else "tender",
            title=args.title,
            buyer_name=args.buyer,
            reference=args.reference,
            deadline_at=limit,
        ),
    )
    return done_on(
        ask,
        bid,
        "Dossier créé.",
        "dce",
        date_limite=moment(limit),
        ensuite="déposer les documents reçus" if args.consultation else "déposer le DCE",
    )


def change_tender(ask: Asker, args: arg.TenderChange) -> ToolOut:
    bid = dossier_of(ask, args.what)
    if isinstance(bid, ToolOut):
        return bid
    changes: dict[str, Any] = {}
    if args.status is not None:
        changes["status"] = args.status
    if args.day is not None or args.time is not None:
        before = bid.deadline_at.astimezone(PARIS) if bid.deadline_at else None
        day = args.day or (before.date() if before else None)
        if day is None:
            return asks(ask, bid, "Quel jour ?")
        if args.time is None:
            return asks(ask, bid, _HOUR)
        changes["deadline_at"] = _limit(day, args.time)
    if args.title is not None:
        changes["title"] = args.title
    if args.buyer is not None:
        changes["buyer_name"] = args.buyer
    if args.reference is not None:
        changes["reference"] = args.reference
    if args.amount_euros is not None:
        if not ask.prices:
            return ToolOut(ok=False, facts={"probleme": "Ce compte ne voit pas les prix."})
        if ask.told(args.amount_euros) is None:
            return asks(ask, bid, "Quel est le montant de l'offre déposée ?")
        changes["submitted_amount_cents"] = round_cents(args.amount_euros * 100)
    if not changes:
        return asks(ask, bid, "Que faut-il changer dans ce dossier ?")
    bid = bids_svc.update_bid(ask.db, ask.user, bid, BidPatch(**changes))
    cents = changes.get("submitted_amount_cents")
    return done_on(
        ask,
        bid,
        "Dossier mis à jour.",
        etat=BID_NAMES.get(bid.status, bid.status),
        date_limite=moment(bid.deadline_at) if "deadline_at" in changes else None,
        acheteur=args.buyer,
        reference=args.reference,
        montant=f"{euros(cents)} HT" if cents else None,
        a_savoir=NEVER_SUBMITS if args.status == "submitted" else None,
    )


# ---------- its DCE, its memoir, its documents ---------------------------------------------


def _dce(ask: Asker, bid: Bid) -> ToolOut:
    there = ask.db.scalar(select(DceVersion.id).where(DceVersion.bid_id == bid.id).limit(1))
    shared = bid.tender_id is not None and dce_share.available(ask.db, [bid.tender_id])
    if there is None and shared:
        dce_share.by_hand(ask.db, bid, ask.queue)
        text = "Le DCE était déjà dans Pilao : il se copie dans le dossier."
        return done_on(ask, bid, text, "dce")
    mode = ask.org.dce_retrieval_mode
    if mode is None and there is None:
        return ToolOut(
            ok=False,
            facts={
                "a_demander": "Récupérer les DCE au nom de l'entreprise, ou anonymement ? Le choix "
                "se fait une fois, avec dce_robot."
            },
            open=_screen(bid, "dce"),
            cards=cards_of(ask, bid),
        )
    fetch = dce_retrieval.request_retrieval(
        ask.db,
        ask.org,
        ask.user,
        bid,
        mode=None,
        remember=False,
        contact=None,
        queue=ask.queue,
    )
    text = "Le robot va chercher le DCE : quelques minutes. Pilao dira ici quand il est arrivé."
    return done_on(ask, bid, text, "dce", fetch.id)


def _memoir(ask: Asker, bid: Bid) -> Memoir:
    return missing.latest_memoir(ask.db, bid) or memoir_svc.create_memoir(
        ask.db, ask.user, bid, ask.means.embedder
    )


def _empty_profile(ask: Asker, bid: Bid) -> str | None:
    gaps = missing.missing_for_bid(ask.db, bid).profile_gaps
    empty = [
        word
        for word, is_empty in (
            ("l'équipe", gaps.staff),
            ("le matériel", gaps.equipment),
            ("les références", gaps.references),
        )
        if is_empty
    ]
    return ", ".join(empty) or None


def _write(ask: Asker, bid: Bid) -> ToolOut:
    memoir = _memoir(ask, bid)
    empty = _empty_profile(ask, bid) if memoir.status == "draft" else None
    if empty is not None:
        price = credits_spent(ask, "memoir_generation", spent=False)
        waits = consent.first(
            ask,
            f"Il manque dans le profil : {empty}. Le mémoire aura des trous à compléter. Je le "
            f"rédige quand même ({price}) ?",
            "write",
            memoir.id,
        )
        if waits is not None:
            return waits.model_copy(update={"cards": cards_of(ask, bid)})
    memoir_drafting.start_generation(ask.db, ask.user, memoir, ask.queue)
    return done_on(
        ask,
        bid,
        "Le mémoire se rédige : quelques minutes. Pilao dira ici quand il est prêt.",
        "memoire",
        memoir.id,
        credits=credits_spent(ask, "memoir_generation"),
    )


NO_ACT = (
    "Le DCE de ce dossier n'a pas d'acte d'engagement que Pilao sait remplir. L'acheteur le fait "
    "souvent signer après son choix : faut-il regarder ce que dit le règlement ?"
)


def _acts(ask: Asker, bid: Bid, lot: str | None) -> list[DceFile] | ToolOut:
    """The acts to fill: the one of the lots of the dossier, or the question to ask."""
    acts = commitment.acts_of(ask.db, bid)
    if lot is not None:
        wanted = lots_in(lot) or lots_in(f"lot {lot}")
        acts = [a for a in acts if act_lot(a.path) in wanted]
    else:
        acts = [a for a in acts if not commitment.other_lot(bid, a)]
    if len(acts) > 1 or (lot is not None and not acts):
        names = [file_name(a.path) for a in acts or commitment.acts_of(ask.db, bid)]
        return asks(ask, bid, "Quel acte d'engagement remplir ? Pour quel lot ?", actes=names)
    return acts


def _made_said(ask: Asker, doc: GeneratedDocument) -> dict[str, Any]:
    left = [x for x in gaps.lines_of([doc], ask.prices).values() if x.open]
    record = ask.db.get(File, doc.file_id) if doc.kind == commitment.KIND else None
    return said(
        document=record.filename if record else FORMS[doc.kind][0], a_completer=len(left) or None
    )


def _forms(ask: Asker, bid: Bid, one: str | None, lot: str | None) -> ToolOut:
    kinds = [k for k in FORMS if one in (None, k)]
    acts = commitment.to_join(ask.db, bid) if one is None else []
    if one == commitment.KIND:
        named = _acts(ask, bid, lot)
        if isinstance(named, ToolOut):
            return named
        if not named:
            return asks(ask, bid, NO_ACT)
        acts = named
    storage = ask.means.storage
    made = [documents.generate_form(ask.db, ask.org, ask.user, bid, k, storage) for k in kinds]
    amount, notes = None, []
    for act in acts:
        try:
            doc = commitment.generate(ask.db, ask.org, ask.user, bid, act, storage)
        except ApiError as exc:
            if one is not None:
                return ToolOut(ok=False, facts=said(probleme=exc.message), cards=cards_of(ask, bid))
            notes.append(exc.message)
            continue
        made.append(doc)
        notes += doc.meta["notes"]
        told = commitment.amount_of(ask.db, bid, act, doc) if ask.prices else None
        if told is not None and told.note is not None:
            amount = told.note
    out = done_on(
        ask,
        bid,
        "Préparé, à relire et à signer.",
        "documents",
        documents=[_made_said(ask, d) for d in made],
        a_completer=gaps.asked_by(made, ask.prices)[:25] or None,
        montant=amount,
        reste_a_l_entreprise=notes or None,
    )
    hidden = made[0].meta.get("priced") and not ask.prices
    if len(made) == 1 and made[0].file_id is not None and not hidden:
        return out.model_copy(update={"open": f"/fichier/{made[0].file_id}"})
    return out


def _export(ask: Asker, bid: Bid, step: str) -> ToolOut:
    memoir = missing.latest_memoir(ask.db, bid)
    if memoir is None:
        return asks(ask, bid, "Le mémoire n'existe pas encore : faut-il le rédiger ?")
    warnings = (
        exports.export_check(ask.db, memoir).warnings
        if memoir.status not in ("draft", "generating")
        else []
    )
    if warnings:
        question = f"Il reste à voir : {' '.join(warnings)} Je prépare le fichier quand même ?"
        waits = consent.first(ask, question, "export", step, memoir.id)
        if waits is not None:
            return waits.model_copy(update={"cards": cards_of(ask, bid)})
    fmt = {"pdf": "pdf", "word": "docx", "zip": "zip", "frame": "frame"}[step]
    doc = exports.request_export(ask.db, ask.user, memoir, fmt, bool(warnings), ask.queue)
    if doc.status == "error":
        return ToolOut(ok=False, facts={"probleme": doc.error})
    text = f"Le fichier se prépare ({_FILES[step]}). Pilao l'ouvrira ici dès qu'il est prêt."
    return done_on(ask, bid, text, "export", doc.id)


def work_on_tender(ask: Asker, args: arg.TenderWork) -> ToolOut:
    bid = dossier_of(ask, args.what)
    if isinstance(bid, ToolOut):
        return bid
    if args.step == "get_dce":
        return _dce(ask, bid)
    if args.step == "prepare_memoir":
        known = missing.latest_memoir(ask.db, bid)
        memoir = known or _memoir(ask, bid)
        titles = ask.db.scalars(
            select(MemoirSection.title)
            .where(MemoirSection.memoir_id == memoir.id)
            .order_by(MemoirSection.position)
        ).all()
        return done_on(
            ask,
            bid,
            "Il existe déjà." if known else "Plan du mémoire préparé, à relire.",
            "memoire",
            chapitres=list(titles)[:20],
            ensuite=(
                "le rédiger : " + credits_spent(ask, "memoir_generation", spent=False)
                if memoir.status == "draft"
                else None
            ),
        )
    if args.step == "write_memoir":
        return _write(ask, bid)
    if args.step == "forms":
        return _forms(ask, bid, args.form, args.lot)
    return _export(ask, bid, args.step)


def rewrite_chapter(ask: Asker, args: arg.ChapterRewrite) -> ToolOut:
    bid = dossier_of(ask, args.what)
    if isinstance(bid, ToolOut):
        return bid
    sections = chapters_of(ask, bid)
    if not sections:
        return asks(ask, bid, "Le mémoire n'existe pas encore : faut-il le rédiger ?")
    found = chapters_named(sections, args.chapter)
    if len(found) != 1:
        titles = [s.title for s in found or sections][:20]
        return asks(ask, bid, "Quel chapitre ?", chapitres=titles)
    section = found[0]
    free = section.id in credits.free_relaunches(ask.db, section.memoir_id, [section])
    memoir_drafting.regenerate_section(ask.db, ask.user, section, args.instruction, [], ask.queue)
    return done_on(
        ask,
        bid,
        "Le chapitre se rédige de nouveau. Pilao dira ici quand il est prêt.",
        "memoire",
        section.id,
        chapitre=section.title,
        credits=None if free else credits_spent(ask, "chapter_regeneration"),
    )


# ---------- the notices --------------------------------------------------------------------


def _notice_of(
    ask: Asker, what: str, states: Sequence[str]
) -> tuple[TenderMatch, Tender] | ToolOut:
    """The notice these words name, or the question to ask."""
    rows = [
        row
        for state in states
        for row in tenders.list_matches(ask.db, tenders.MatchFilter(state))[0]
    ]
    words = said_words(what)
    found = [(m, t) for m, t in rows if matches(words, [t.title, t.buyer_name or ""])]
    exact = [(m, t) for m, t in found if normalize_name(t.title) == normalize_name(what)]
    found = exact if len(exact) == 1 else found
    if len(found) != 1:
        return ToolOut(
            ok=False,
            facts=said(
                a_demander=(
                    "Laquelle de ces annonces ?"
                    if found
                    else "Aucune annonce trouvée : "
                    "demandez d'autres mots de l'objet ou l'acheteur."
                ),
                nombre=len(found),
                annonces=[
                    said(objet=t.title, acheteur=t.buyer_name, date_limite=moment(t.deadline_at))
                    for _, t in found[:8]
                ],
            ),
        )
    return found[0]


def follow_notice(ask: Asker, args: arg.NoticeStep) -> ToolOut:
    states = {"follow": ("new", "dismissed"), "dismiss": ("new",), "restore": ("dismissed",)}
    named = _notice_of(ask, args.what, states[args.step])
    if isinstance(named, ToolOut):
        return named
    _, tender = named
    if args.step == "follow":
        with_bid = has_module(ask.org, "reponse")
        bid = tenders.track(ask.db, ask.user, tender.id, create_bid=with_bid)
        if bid is None:
            facts = {"fait": "Annonce suivie.", "annonce": tender.title}
            return ToolOut(ok=True, facts=facts, open="/annonces?statut=tracked")
        dce_share.to_dossier(ask.db, bid, ask.queue)
        return done_on(ask, bid, "Annonce suivie : son dossier est ouvert.")
    if args.step == "dismiss":
        tenders.dismiss(ask.db, ask.user, tender.id, args.reason or BY_VOICE)
    else:
        tenders.restore(ask.db, ask.user, tender.id)
    text = "Annonce écartée." if args.step == "dismiss" else "Annonce remise dans la liste."
    return ToolOut(
        ok=True,
        facts={"fait": text, "annonce": tender.title},
        open="/annonces" if args.step == "restore" else "/annonces?statut=dismissed",
        cards=[_notice_card(tender)],
    )


def _notice_card(tender: Tender, href: str = "/annonces") -> CardOut:
    return CardOut(
        kind="notice",
        id=tender.id,
        title=tender.title,
        detail=tender.buyer_name or "",
        href=href,
    )


# ---------- who won before ------------------------------------------------------------------


def who_won(ask: Asker, args: arg.WhoWon) -> ToolOut:
    """« Qui a gagné avant » (ADR-096), of a dossier, else of a notice of the watch."""
    named = dossier_of(ask, args.what) if ask.bids else None
    if isinstance(named, Bid):
        where, cards = _screen(named), cards_of(ask, named)
        if not named.buyer_name and named.tender_id is None and named.kind == "tender":
            return asks(ask, named, "Qui est l'acheteur de ce marché ?")
        found = searches.for_bid(ask.db, named, ask.queue)
        found = _waited(ask, found, lambda: searches.for_bid(ask.db, named, ask.queue))
    else:
        watched = "veille" in ask.org.modules
        if named is not None and (not watched or "plusieurs" in named.facts):
            return named
        one = _notice_of(ask, args.what, ("new", "tracked", "dismissed"))
        if isinstance(one, ToolOut):
            return one
        match, notice = one
        tab = {} if match.status == "new" else {"statut": match.status}
        where = "/annonces?" + urlencode({"q": notice.title[:80]} | tab)
        cards = [_notice_card(notice, where)]
        found = searches.for_tender(ask.db, notice, ask.queue)
        found = _waited(ask, found, lambda: searches.for_tender(ask.db, notice, ask.queue))
    if found.status == "error":
        text = "Les données publiques ne répondent pas pour le moment : réessayez plus tard."
        return ToolOut(ok=False, facts={"probleme": text}, cards=cards)
    if found.status == "searching":
        text = "La recherche est en cours. Redemandez dans une minute."
        return ToolOut(ok=True, facts={"fait": text}, cards=cards)
    return ToolOut(
        ok=True,
        facts=said(
            acheteur=found.buyer_name,
            resultat=None if found.before else "Aucun marché d'avant trouvé pour ce besoin.",
            marche_d_avant=[_won(a) for a in found.before],
            autres_marches_de_l_acheteur=[_won(a) for a in found.others[:5]],
            a_savoir=_unread(found),
        ),
        open=where,
        cards=cards,
    )


def _waited(ask: Asker, found: PastAwardsOut, again: Callable[[], PastAwardsOut]) -> PastAwardsOut:
    """The lists answer in two or three seconds: the person waits for them, not for ever."""
    until = monotonic() + WAIT_SECONDS
    while found.status == "searching" and monotonic() < until:
        sleep(0.5)
        found = again()
    return found


_LISTS = {
    "decp": "données publiques du ministère de l'Économie",
    "boamp": "avis d'attribution du BOAMP",
}


def _won(a: PastAwardOut) -> dict[str, Any]:
    amount = euros(a.published_amount_cents)
    return said(
        objet=a.title,
        lot=a.lot,
        titulaire=[w.name or f"SIRET {w.siret}" for w in a.winners],
        montant_ht=f"{amount} (maximum d'un accord-cadre)" if amount and a.ceiling else amount,
        par_an_ht=euros(a.published_yearly_cents),
        **{("avis_publie_le" if a.dated_by == "notice" else "signe_le"): long_day(a.signed_on)},
        duree_mois=a.months,
        finit_le=long_day(a.ends_on) if a.ends_on else None,
        offres_recues=a.offers,
        avis=a.note,
        source=_LISTS[a.source],
    )


def _unread(found: PastAwardsOut) -> str | None:
    if found.missing:
        lists = " et ".join(_LISTS[m] for m in found.missing)
        return f"Une source n'a pas répondu ({lists}) : le résultat peut être incomplet."
    if not found.buyer_known:
        return "Acheteur non reconnu avec certitude : seuls les avis à son nom ont été lus."
    return None
