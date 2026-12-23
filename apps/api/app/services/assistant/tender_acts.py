"""What the person orders on a tender (ADR-077): its state, its dates, its DCE, the memoir, the
documents, what is missing, the notices. The same services, credits and refusals as the screens;
what takes minutes is told in the conversation once it is over. Pilao never submits an offer."""

from datetime import date, datetime, time
from typing import Any

from sqlalchemy import select

from app.db.models import Bid, DceVersion, Memoir, MemoirSection
from app.domain.assistant import euros, said_words
from app.domain.crm import matches, normalize_name
from app.domain.crm_billing import round_cents
from app.exports.dc_forms import FORMS
from app.modules import has_module
from app.schemas.assistant import CardOut, ToolOut
from app.schemas.bids import BidIn, BidPatch
from app.services import bids as bids_svc
from app.services import (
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
from app.services.assistant import arguments as arg
from app.services.assistant import consent
from app.services.assistant.asker import Asker
from app.services.assistant.dossier import cards_of, dossier_of
from app.services.assistant.facts import credits_spent, moment, said
from app.services.crm_clients import BID_NAMES
from app.services.documents import PARIS

BY_VOICE = "Écartée avec l'assistant"
NEVER_SUBMITS = "Pilao ne dépose jamais l'offre : elle se dépose sur la plateforme de l'acheteur."
_HOUR = "Date limite : à quelle heure ?"
_FILES = {"pdf": "PDF", "word": "Word", "zip": "ZIP du dossier", "frame": "cadre de l'acheteur"}


def _screen(bid: Bid, step: str | None = None) -> str:
    return f"/dossiers/{bid.id}" + (f"?onglet={step}" if step else "")


def _done(
    ask: Asker, bid: Bid, text: str, step: str | None = None, follows: Any = None, **facts: Any
) -> ToolOut:
    return ToolOut(
        ok=True,
        facts=said(fait=text, dossier=bid.title, **facts),
        open=_screen(bid, step),
        cards=cards_of(ask, bid),
        follows=[follows] if follows else [],
    )


def _asks(ask: Asker, bid: Bid | None, question: str, **facts: Any) -> ToolOut:
    cards = cards_of(ask, bid) if bid else []
    return ToolOut(ok=False, facts=said(a_demander=question, **facts), cards=cards)


def _limit(day: date, hour: time) -> datetime:
    return datetime.combine(day, hour, PARIS)


# ---------- the dossier itself -------------------------------------------------------------


def new_tender(ask: Asker, args: arg.NewTender) -> ToolOut:
    if args.day is not None and args.time is None:
        return _asks(ask, None, _HOUR)
    title = normalize_name(args.title)
    for known in ask.db.scalars(select(Bid).where(Bid.status.in_(("to_review", "in_progress")))):
        if normalize_name(known.title) == title:
            return _done(ask, known, "Ce dossier existe déjà : rien n'est créé.")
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
    return _done(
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
            return _asks(ask, bid, "Quel jour ?")
        if args.time is None:
            return _asks(ask, bid, _HOUR)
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
            return _asks(ask, bid, "Quel est le montant de l'offre déposée ?")
        changes["submitted_amount_cents"] = round_cents(args.amount_euros * 100)
    if not changes:
        return _asks(ask, bid, "Que faut-il changer dans ce dossier ?")
    bid = bids_svc.update_bid(ask.db, ask.user, bid, BidPatch(**changes))
    cents = changes.get("submitted_amount_cents")
    return _done(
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
        return _done(ask, bid, text, "dce")
    mode = ask.org.dce_retrieval_mode
    if mode is None and there is None:
        return ToolOut(
            ok=False,
            facts={
                "probleme": "La première fois, le choix se fait à l'écran : récupérer le DCE au "
                "nom de l'entreprise ou sans donner son nom."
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
    return _done(ask, bid, text, "dce", fetch.id)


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
    return _done(
        ask,
        bid,
        "Le mémoire se rédige : quelques minutes. Pilao dira ici quand il est prêt.",
        "memoire",
        memoir.id,
        credits=credits_spent(ask, "memoir_generation"),
    )


def _forms(ask: Asker, bid: Bid, one: str | None) -> ToolOut:
    made = [
        documents.generate_form(ask.db, ask.org, ask.user, bid, kind, ask.means.storage)
        for kind in ([one] if one else list(FORMS))
    ]
    out = _done(
        ask,
        bid,
        "Préparé, à relire et à signer.",
        "documents",
        documents=[
            said(document=FORMS[d.kind][0], a_completer=len(d.to_complete) or None) for d in made
        ],
    )
    if len(made) == 1 and made[0].file_id is not None:
        return out.model_copy(update={"open": f"/fichier/{made[0].file_id}"})
    return out


def _export(ask: Asker, bid: Bid, step: str) -> ToolOut:
    memoir = missing.latest_memoir(ask.db, bid)
    if memoir is None:
        return _asks(ask, bid, "Le mémoire n'existe pas encore : faut-il le rédiger ?")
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
    return _done(ask, bid, text, "export", doc.id)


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
        return _done(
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
        return _forms(ask, bid, args.form)
    return _export(ask, bid, args.step)


def rewrite_chapter(ask: Asker, args: arg.ChapterRewrite) -> ToolOut:
    bid = dossier_of(ask, args.what)
    if isinstance(bid, ToolOut):
        return bid
    memoir = missing.latest_memoir(ask.db, bid)
    sections = (
        ask.db.scalars(
            select(MemoirSection)
            .where(MemoirSection.memoir_id == memoir.id)
            .order_by(MemoirSection.position)
        ).all()
        if memoir
        else []
    )
    if not sections:
        return _asks(ask, bid, "Le mémoire n'existe pas encore : faut-il le rédiger ?")
    exact = [s for s in sections if normalize_name(s.title) == normalize_name(args.chapter)]
    found = exact or [s for s in sections if matches(args.chapter, [s.title])]
    if len(found) != 1:
        titles = [s.title for s in found or sections][:20]
        return _asks(ask, bid, "Quel chapitre ?", chapitres=titles)
    section = found[0]
    free = section.id in credits.free_relaunches(ask.db, section.memoir_id, [section])
    memoir_drafting.regenerate_section(ask.db, ask.user, section, args.instruction, [], ask.queue)
    return _done(
        ask,
        bid,
        "Le chapitre se rédige de nouveau. Pilao dira ici quand il est prêt.",
        "memoire",
        section.id,
        chapitre=section.title,
        credits=None if free else credits_spent(ask, "chapter_regeneration"),
    )


def fill_missing(ask: Asker, args: arg.MissingFilled) -> ToolOut:
    bid = dossier_of(ask, args.what)
    if isinstance(bid, ToolOut):
        return bid
    items = missing.missing_for_bid(ask.db, bid).items
    wanted = normalize_name(args.missing)
    exact = [i for i in items if normalize_name(i.text) == wanted]
    found = exact or [i for i in items if matches(said_words(args.missing), [i.text])]
    if len(found) != 1:
        return _asks(
            ask,
            bid,
            "Lequel de ces manques ?" if items else "Il ne manque plus rien dans ce dossier.",
            manques=[i.text for i in found or items][:25] or None,
        )
    item = found[0]
    if not item.sections:
        return ToolOut(
            ok=False,
            facts={
                "probleme": f"« {item.text} » se complète dans le profil de l'entreprise ou dans "
                "le document lui-même, à l'écran."
            },
            open=_screen(bid, "memoire"),
        )
    if args.remove:
        left = missing.remove_marker(ask.db, ask.user, bid, item.key)
        text = f"Phrase retirée : « {item.text} »."
    elif args.answer is None:
        return _asks(ask, bid, f"« {item.text} » : quelle est la réponse ?")
    else:
        left = missing.answer_marker(ask.db, ask.user, bid, item.key, args.answer)
        text = f"Complété : « {item.text} » → « {args.answer} »."
    return _done(ask, bid, text, "memoire", reste_a_completer=len(left.items))


# ---------- the notices --------------------------------------------------------------------


def follow_notice(ask: Asker, args: arg.NoticeStep) -> ToolOut:
    states = {"follow": ("new", "dismissed"), "dismiss": ("new",), "restore": ("dismissed",)}
    rows = [
        row
        for state in states[args.step]
        for row in tenders.list_matches(ask.db, tenders.MatchFilter(state))[0]
    ]
    words = said_words(args.what)
    found = [(m, t) for m, t in rows if matches(words, [t.title, t.buyer_name or ""])]
    exact = [(m, t) for m, t in found if normalize_name(t.title) == normalize_name(args.what)]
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
    _, tender = found[0]
    if args.step == "follow":
        with_bid = has_module(ask.org, "reponse")
        bid = tenders.track(ask.db, ask.user, tender.id, create_bid=with_bid)
        if bid is None:
            facts = {"fait": "Annonce suivie.", "annonce": tender.title}
            return ToolOut(ok=True, facts=facts, open="/annonces?statut=tracked")
        dce_share.to_dossier(ask.db, bid, ask.queue)
        return _done(ask, bid, "Annonce suivie : son dossier est ouvert.")
    if args.step == "dismiss":
        tenders.dismiss(ask.db, ask.user, tender.id, args.reason or BY_VOICE)
    else:
        tenders.restore(ask.db, ask.user, tender.id)
    text = "Annonce écartée." if args.step == "dismiss" else "Annonce remise dans la liste."
    return ToolOut(
        ok=True,
        facts={"fait": text, "annonce": tender.title},
        open="/annonces" if args.step == "restore" else "/annonces?statut=dismissed",
        cards=[
            CardOut(
                kind="notice",
                id=tender.id,
                title=tender.title,
                detail=tender.buyer_name or "",
                href="/annonces",
            )
        ],
    )
