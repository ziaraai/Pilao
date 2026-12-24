"""What the person says of a tender, written where they say it (ADR-077): on one element of its
analysis or on the whole of it, then validated, kept or removed on their word. The same service
as the screen, with the same price: a note is free, a point read again costs a credit."""

import uuid
from datetime import UTC, datetime, timedelta

from app.db.models import AnalysisComment, Bid, DceAnalysis
from app.domain import analysis_points as points
from app.schemas.assistant import ToolOut
from app.schemas.bids import AnalysisCommentIn
from app.services import analysis_comments as svc
from app.services.assistant import arguments as arg
from app.services.assistant.asker import Asker
from app.services.assistant.dossier import analysis_of, cards_of, dossier_of
from app.services.assistant.facts import Facts, credits_spent, said
from app.services.company_word import comments_of

SHOWN = 8
JUST_NOW = timedelta(minutes=10)  # « valide-le »: the one just written
READS = "L'IA relit ce point dans le DCE : la réponse s'affiche sous le point dans une minute."
Place = tuple[str, str | None]


def _screen(bid: Bid, comment: AnalysisComment | None = None) -> str:
    href = f"/dossiers/{bid.id}?onglet=analyse"
    return f"{href}&commentaire={comment.id}" if comment is not None else href


def _ask(question: str, **more: object) -> ToolOut:
    return ToolOut(ok=False, facts={"a_demander": question, **more})


def _label(analysis: DceAnalysis, place: Place) -> str:
    return points.bare_label(points.label_of(analysis.data or {}, *place))


def _place(
    analysis: DceAnalysis | None, item: str | None, point: str | None
) -> Place | ToolOut | None:
    """Where the person speaks of: one point, None for the whole analysis, or the question."""
    if (item is None and point is None) or analysis is None or analysis.data is None:
        return None
    data = analysis.data
    if item is None:
        assert point is not None
        if point != "requirements":
            return (point, None)
        return _ask("Quelle exigence du CCTP ? Demandez ses mots.")
    found = points.named(data, item, point) or (points.named(data, item) if point else [])
    if len(found) == 1:
        return found[0]
    if found:
        return _ask(
            "Plusieurs éléments correspondent : demandez lequel.",
            elements=[_label(analysis, f) for f in found[:SHOWN]],
        )
    if point is not None and points.POINTS[point].item_key is None:
        return (point, None)
    return _ask(
        "Aucun élément de l'analyse ne porte ces mots : relisez l'analyse, ou demandez lequel.",
        rubriques=[p.label for p in points.POINTS.values()],
    )


def _told(comment: AnalysisComment) -> Facts:
    return {"sur": points.bare_label(comment.label), "commentaire": comment.text}


# ---------- write ---------------------------------------------------------------------------


def note_on_tender(ask: Asker, args: arg.TenderNote) -> ToolOut:
    bid = dossier_of(ask, args.what)
    if isinstance(bid, ToolOut):
        return bid
    analysis = analysis_of(ask, bid)
    place = _place(analysis, args.item, args.point)
    if isinstance(place, ToolOut):
        return place
    point, item = place or (points.ALL, None)
    same = next(  # heard twice, or the model repeats itself: once is enough
        (
            c
            for c in reversed(comments_of(ask.db, bid.id))
            if (c.point, c.item, c.text) == (point, item, args.text) and c.status != "error"
        ),
        None,
    )
    now = args.apply_now and point != points.ALL
    if same is None:
        data = AnalysisCommentIn(point=point, item=item, text=args.text, later=not now)
        comment = svc.ask(ask.db, ask.user, bid, data, ask.queue)
    elif now and analysis is not None and svc.can_validate(same, analysis):
        comment = svc.validate(ask.db, ask.user, bid, same.id, ask.queue)
    else:
        comment, now = same, False
    facts = {"dossier": bid.title} | _told(comment)
    follows: list[uuid.UUID] = []
    if now:
        facts |= {"fait": READS, "credits": credits_spent(ask, svc.ACTION)}
        follows = [comment.id]
    elif point == points.ALL:
        facts["fait"] = "Commentaire noté sur toute l'analyse."
        facts["pour_l_appliquer"] = (
            "Noté sur toute l'analyse. « Relancer l'analyse » (rerun_analysis) relit tout le DCE "
            "avec ce commentaire, si la personne le demande."
        )
    else:
        facts["fait"] = "Commentaire noté sur ce point."
        facts["etat"] = (
            "Noté sur ce point, gratuit. Si la personne dit de valider : settle_comment, "
            f"{credits_spent(ask, svc.ACTION, spent=False)}."
        )
    return ToolOut(
        ok=True,
        facts=facts,
        open=_screen(bid, comment),
        cards=cards_of(ask, bid),
        follows=follows,
    )


# ---------- validate, keep, remove -----------------------------------------------------------

_NONE = {
    "validate": "Aucun commentaire n'attend d'être validé sur ce dossier.",
    "keep": "Aucun commentaire de ce dossier n'attend « Garder ma version ».",
    "remove": "Aucun commentaire à effacer.",
}


def _able(comment: AnalysisComment, analysis: DceAnalysis, do: str) -> bool:
    if do == "validate":
        return svc.can_validate(comment, analysis)
    if do == "keep":
        return comment.verdict == "kept" and comment.dce_analysis_id == analysis.id
    return comment.status != "reading"


def _among(
    ask: Asker, found: list[AnalysisComment], place: Place | None, words: str | None
) -> list[AnalysisComment]:
    """Those the person speaks of: on this point, else holding these words, else the last one
    if they have just written it."""
    if place is not None:
        return [c for c in found if (c.point, c.item) == place]
    if words is not None:
        return [c for c in found if points.holds(words, f"{c.label} {c.text}")]
    if len(found) > 1:
        last = found[-1]
        recent = last.created_at > datetime.now(UTC) - JUST_NOW
        if last.created_by == ask.user.id and recent:
            return [last]
    return found


def settle_comment(ask: Asker, args: arg.CommentDeed) -> ToolOut:
    bid = dossier_of(ask, args.what)
    if isinstance(bid, ToolOut):
        return bid
    analysis = analysis_of(ask, bid)
    if analysis is None or analysis.data is None:
        return ToolOut(ok=False, facts={"probleme": svc.NOT_READY})
    everyone = comments_of(ask.db, bid.id)
    able = [c for c in everyone if _able(c, analysis, args.do)]
    place = _place(analysis, args.item, args.point)
    chosen = (
        able
        if args.every
        else _among(ask, able, None if isinstance(place, ToolOut) else place, args.item)
    )
    if not chosen:
        whole = args.do == "validate" and any(
            c.point == points.ALL and svc.waiting(c, analysis) for c in everyone
        )
        if whole and not able:
            return ToolOut(
                ok=False,
                facts={"probleme": f"{svc.WHOLE} L'outil est rerun_analysis."},
            )
        if not able:
            return ToolOut(ok=False, facts={"probleme": _NONE[args.do]})
        chosen = able
    if len(chosen) > 1 and not args.every:
        return _ask(
            "Plusieurs commentaires : demandez lequel, ou tous.",
            commentaires=[_told(c) for c in chosen[:SHOWN]],
        )
    if args.do == "validate":
        done = [svc.validate(ask.db, ask.user, bid, c.id, ask.queue) for c in chosen]
        state = {"fait": READS, "credits": credits_spent(ask, svc.ACTION, len(done))}
    elif args.do == "keep":
        for c in chosen:
            svc.keep(ask.db, ask.user, bid, c.id)
        done, state = chosen, {"fait": "Votre version est gardée dans l'analyse."}
    else:
        told = [_told(c) for c in chosen]
        for c in chosen:
            svc.remove(ask.db, ask.user, bid, c.id)
        return ToolOut(
            ok=True,
            facts={"fait": "Commentaire effacé.", "dossier": bid.title, "effaces": told},
            open=_screen(bid),
            cards=cards_of(ask, bid),
        )
    return ToolOut(
        ok=True,
        facts=said(dossier=bid.title, commentaires=[_told(c) for c in done]) | state,
        open=_screen(bid, done[-1]),
        cards=cards_of(ask, bid),
        follows=[c.id for c in done] if args.do == "validate" else [],
    )


# ---------- the whole analysis again ---------------------------------------------------------


def rerun_analysis(ask: Asker, args: arg.Rerun) -> ToolOut:
    bid = dossier_of(ask, args.what)
    if isinstance(bid, ToolOut):
        return bid
    analysis = svc.relaunch(ask.db, ask.user, bid, args.comment, ask.queue)
    if analysis.status == "error":
        return ToolOut(ok=False, facts={"probleme": analysis.error})
    return ToolOut(
        ok=True,
        facts=said(
            dossier=bid.title,
            commentaire_ajoute=args.comment,
            fait="L'analyse est relancée avec tous les commentaires : quelques minutes. Pilao "
            "dira ici ce qui a changé.",
            credits=credits_spent(ask, "dce_analysis"),
        ),
        open=_screen(bid),
        cards=cards_of(ask, bid),
        follows=[analysis.id],
    )
