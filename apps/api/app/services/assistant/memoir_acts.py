"""The assistant changes the memoir as the person says (ADR-078): a passage, a chapter, or every
chapter that speaks of it; and takes the last change back. It is the comment of the screen: the
same rules, the same answer, told in the conversation when it is written."""

from sqlalchemy import select

from app.core.errors import ApiError
from app.db.models import MemoirComment, MemoirSection
from app.domain.crm import matches
from app.domain.passages import Passage, passages
from app.schemas.assistant import ToolOut
from app.services import credits, memoir_comments
from app.services.assistant import arguments as arg
from app.services.assistant.asker import Asker
from app.services.assistant.dossier import (
    chapter_screen,
    chapters_named,
    chapters_of,
    dossier_of,
)
from app.services.assistant.facts import credits_spent
from app.services.assistant.tender_acts import asks, done_on

SHOWN = 6  # the passages named when several say the same


def _short(text: str) -> str:
    line = " ".join(text.split())
    return line if len(line) <= 160 else f"{line[:160]}…"


def change_memoir(ask: Asker, args: arg.MemoirChange) -> ToolOut:
    bid = dossier_of(ask, args.what)
    if isinstance(bid, ToolOut):
        return bid
    chapters = chapters_of(ask, bid)
    if not any(s.content_md for s in chapters):
        return asks(ask, bid, "Le mémoire n'est pas encore rédigé : faut-il le rédiger ?")
    among = chapters
    if args.chapter:
        among = chapters_named(chapters, args.chapter)
        if len(among) != 1:
            titles = [s.title for s in among or chapters][:20]
            return asks(ask, bid, "Quel chapitre ?", chapitres=titles)
    if args.undo:
        comment = ask.db.scalars(
            select(MemoirComment)
            .where(
                MemoirComment.section_id.in_([s.id for s in among]),
                MemoirComment.outcome == "changed",
                MemoirComment.undone.is_(False),
            )
            .order_by(MemoirComment.created_at.desc())
        ).first()
        if comment is None:
            return asks(ask, bid, "Aucune correction à annuler : que faut-il changer ?")
        memoir_comments.undo_change(ask.db, ask.user, comment)
        text = f"Correction annulée : « {comment.text} »."
        out = done_on(ask, bid, text, "memoire", chapitre=comment.chapter)
        out.open = chapter_screen(bid, comment.section_id)
        return out
    if args.change is None:
        return asks(ask, bid, "Que faut-il changer, exactement ?")

    found: list[tuple[MemoirSection, Passage]] = []
    if args.passage:
        found = [
            (section, p)
            for section in among
            for p in passages(section.content_md or "")
            if matches(args.passage, [p.text])
        ]
    targets: list[tuple[MemoirSection, Passage | None]]
    if args.everywhere and found:  # one comment for each chapter that speaks of it
        targets = [(s, None) for s in among if any(s is section for section, _ in found)]
    elif len(found) == 1:
        targets = [found[0]]
    elif found:
        shown = [f"« {_short(p.text)} » ({s.title})" for s, p in found[:SHOWN]]
        return asks(ask, bid, "Quel passage ? Ou partout ?", passages=shown)
    elif len(among) == 1:
        targets = [(among[0], None)]
    elif args.everywhere and not args.passage:
        targets = [(s, None) for s in among if s.content_md]
    else:
        titles = [s.title for s in among][:20]
        question = "Je ne trouve pas ce passage : quel chapitre ?" if args.passage else ""
        return asks(ask, bid, question or "Quel chapitre ?", chapitres=titles)

    comments: list[MemoirComment] = []
    waiting: list[str] = []
    for section, passage in targets:
        place = passages(section.content_md or "").index(passage) if passage else None
        words = passage.text if passage else None
        try:
            comments.append(
                memoir_comments.start_change(
                    ask.db, ask.user, section, args.change, words, place, ask.queue
                )
            )
        except ApiError as exc:
            if len(targets) == 1:
                raise
            waiting.append(f"« {section.title} » : {exc.message}")  # the others are corrected
    if not comments:
        return ToolOut(ok=False, facts={"probleme": " ".join(waiting)})
    out = done_on(
        ask,
        bid,
        "Pilao corrige le mémoire. Il dira ici ce qui a changé.",
        "memoire",
        chapitres=[c.chapter for c in comments],
        a_savoir=" ".join(waiting) or None,
        credits=(
            credits_spent(ask, memoir_comments.ACTION, len(comments))
            if credits.price(ask.db, memoir_comments.ACTION)
            else None
        ),
    )
    out.open = chapter_screen(bid, comments[0].section_id)
    out.follows = [c.id for c in comments]
    return out
