"""The assistant changes the memoir as the person says (ADR-078): a passage, a chapter, or every
chapter that speaks of it; and takes the last change back. It is the comment of the screen: the
same rules, the same answer, told in the conversation when it is written. Nothing named: the
passage touched on the screen, else the open chapter (ADR-106)."""

from sqlalchemy import select

from app.core.errors import ApiError
from app.db.models import MemoirComment, MemoirSection
from app.domain.assistant import ref_of
from app.domain.crm import matches
from app.domain.passages import Passage, locate, passages
from app.schemas.assistant import ToolOut
from app.services import credits, memoir_comments
from app.services.assistant import arguments as arg
from app.services.assistant import place_files
from app.services.assistant.asker import Asker
from app.services.assistant.dossier import (
    chapter_screen,
    chapters_named,
    chapters_of,
    dossier_of,
    open_chapter,
)
from app.services.assistant.facts import credits_spent
from app.services.assistant.tender_acts import asks, done_on

SHOWN = 6  # the passages named when several say the same
FILE_CHARS = 12_000  # of the file given: enough for a sheet, a CV, a letter
UNREADABLE = "Rien de lisible dans ce fichier : dites-moi ce qu'il faut écrire."


def _short(text: str) -> str:
    line = " ".join(text.split())
    return line if len(line) <= 160 else f"{line[:160]}…"


def _touched(ask: Asker, section: MemoirSection) -> Passage | None:
    """The passage shown on the screen, in this chapter."""
    found = passages(section.content_md or "")
    at = locate(found, ask.about, -1) if ask.about else None
    return found[at] if at is not None else None


def _document(ask: Asker, words: str) -> tuple[dict[str, str], str] | ToolOut:
    """The file given for the change: its name, its text, and its reference."""
    given = place_files.one_file(ask, words)
    if isinstance(given, ToolOut):
        return given
    item, record = given
    text = place_files.text_of(ask, record, FILE_CHARS)
    if not text:
        facts = {"a_demander": UNREADABLE, place_files.TAKEN: [ref_of(item.id)]}
        return ToolOut(ok=False, facts=facts)
    return {"name": record.filename, "text": text}, ref_of(item.id)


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

    here = open_chapter(ask, bid)
    if here is not None and not here.content_md:
        here = None
    elsewhere: list[str] = []
    found: list[tuple[MemoirSection, Passage]] = []
    if args.passage:
        found = [
            (section, p)
            for section in among
            for p in passages(section.content_md or "")
            if matches(args.passage, [p.text])
        ]
        near = [f for f in found if here is not None and f[0].id == here.id]
        shown_one = _touched(ask, here) if here is not None else None
        near = [f for f in near if f[1] == shown_one] or near
        if not found and here is not None and shown_one is not None:
            near = [(here, shown_one)]  # their words, not quite those of the text
        if len(near) == 1 and not args.everywhere:  # the one they read; the others are told
            elsewhere = [s.title for s, _ in found if s.id != near[0][0].id]
            found = near
    targets: list[tuple[MemoirSection, Passage | None]]
    if args.everywhere and found:  # one comment for each chapter that speaks of it
        targets = [(s, None) for s in among if any(s is section for section, _ in found)]
    elif len(found) == 1:
        targets = [found[0]]
    elif found:
        shown = [f"« {_short(p.text)} » ({s.title})" for s, p in found[:SHOWN]]
        return asks(ask, bid, "Quel passage ? Ou partout ?", passages=shown)
    elif here is not None and not (args.chapter or args.passage or args.everywhere):
        targets = [(here, _touched(ask, here))]
    elif len(among) == 1:
        targets = [(among[0], None)]
    elif args.everywhere and not args.passage:
        targets = [(s, None) for s in among if s.content_md]
    else:
        titles = [s.title for s in among][:20]
        question = "Je ne trouve pas ce passage : quel chapitre ?" if args.passage else ""
        return asks(ask, bid, question or "Quel chapitre ?", chapitres=titles)

    document: dict[str, str] | None = None
    taken: list[str] = []
    if args.file:
        read = _document(ask, args.file)
        if isinstance(read, ToolOut):
            return read
        document, taken = read[0], [read[1]]
    comments: list[MemoirComment] = []
    waiting: list[str] = []
    if elsewhere:
        others = ", ".join(f"« {t} »" for t in dict.fromkeys(elsewhere))
        waiting.append(f"Aussi écrit dans : {others}. À changer aussi ?")
    for section, passage in targets:
        place = passages(section.content_md or "").index(passage) if passage else None
        words = passage.text if passage else None
        try:
            comments.append(
                memoir_comments.start_change(
                    ask.db, ask.user, section, args.change, words, place, ask.queue, document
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
    if taken:
        out.facts[place_files.TAKEN] = taken
    out.open = chapter_screen(bid, comments[0].section_id)
    out.follows = [c.id for c in comments]
    return out
