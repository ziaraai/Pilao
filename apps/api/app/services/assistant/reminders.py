"""« Rappelle-moi… » (ADR-087): one time, to that person alone, in Pilao (the window, its dot) and
by e-mail when the time comes."""

import uuid
from datetime import UTC, date, datetime, time, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.email import Email, Mailer, send_quietly
from app.core.errors import ApiError
from app.db.models import AssistantReminder, Organization, User
from app.domain.assistant import holds_words, long_day, ref_in, ref_of, said_words, this_one
from app.domain.reminders import PARIS, NotADate, due
from app.schemas.assistant import ReminderOut, ToolOut
from app.services.assistant import arguments as arg
from app.services.assistant.asker import Asker
from app.services.assistant.records import ask_for, one_of, refused

MOST = 100  # still to come, for one person
LATE = timedelta(days=2)  # the server was down: older, the e-mail would only surprise


def _now() -> datetime:
    return datetime.now(UTC)


def _hour(at: datetime) -> str:
    here = at.astimezone(PARIS)
    return f"{here.hour} h {here.minute:02d}" if here.minute else f"{here.hour} h"


def when(at: datetime) -> str:
    """« lundi 4 janvier 2027 à 8 h 30 »."""
    return f"{long_day(at.astimezone(PARIS).date())} à {_hour(at)}"


def soon(at: datetime, now: datetime) -> str:
    """The same beside today: « à 15 h », « hier à 8 h 30 »."""
    days = (at.astimezone(PARIS).date() - now.astimezone(PARIS).date()).days
    named = {0: "Aujourd'hui", -1: "Hier", 1: "Demain"}.get(days)
    return f"{named} à {_hour(at)}" if named else when(at)[:1].upper() + when(at)[1:]


def waiting(db: Session, user: User) -> list[AssistantReminder]:
    """Those not done, the first to come first."""
    return list(
        db.scalars(
            select(AssistantReminder)
            .where(AssistantReminder.user_id == user.id, AssistantReminder.done_at.is_(None))
            .order_by(AssistantReminder.due_at, AssistantReminder.created_at)
        )
    )


def listed(db: Session, user: User) -> list[ReminderOut]:
    now = _now()
    return [
        ReminderOut(
            id=r.id, text=r.text, when=soon(r.due_at, now), due=r.due_at <= now, href=r.href
        )
        for r in waiting(db, user)
    ]


def get(db: Session, user: User, reminder_id: uuid.UUID) -> AssistantReminder:
    found = db.get(AssistantReminder, reminder_id)
    if found is None or found.user_id != user.id:
        raise ApiError(404, "not_found", "Ce rappel n'existe plus.")
    return found


def finish(db: Session, user: User, reminder_id: uuid.UUID) -> None:
    get(db, user, reminder_id).done_at = _now()
    db.commit()


def remove(db: Session, user: User, reminder_id: uuid.UUID) -> None:
    db.delete(get(db, user, reminder_id))
    db.commit()


# ---------- the tools ----------------------------------------------------------------------


def _at(day: date | None, clock: time | None, minutes: int | None) -> datetime:
    now = _now()
    return now + timedelta(minutes=minutes) if minutes else due(day, clock, now)


def remind(ask: Asker, args: arg.Reminder) -> ToolOut:
    try:
        at = _at(args.day, args.time, args.in_minutes)
    except NotADate as exc:
        return ask_for(str(exc))
    text = " ".join(args.text.split())  # one line: it is the subject of the e-mail
    pending = waiting(ask.db, ask.user)
    if len(pending) >= MOST:
        return refused(f"Vous avez déjà {MOST} rappels à venir.")
    href = None
    if args.what and ask.kinds:  # a name that matches nothing does not lose the reminder
        found = one_of(ask, args.what, ask.kinds)
        href = None if isinstance(found, ToolOut) else found.href
    if not any(r.text == text and r.due_at == at for r in pending):
        ask.db.add(
            AssistantReminder(
                org_id=ask.org.id, user_id=ask.user.id, text=text, due_at=at, href=href
            )
        )
        ask.db.commit()
    return ToolOut(
        ok=True,
        facts={"fait": f"Je vous le rappelle {_in_words(at)}, ici et par e-mail : « {text} »"},
    )


def _in_words(at: datetime) -> str:
    said = soon(at, _now())
    return said[:1].lower() + said[1:]


def _which(ask: Asker, words: str | None) -> AssistantReminder | ToolOut:
    pending = waiting(ask.db, ask.user)
    if not pending:
        return refused("Vous n'avez aucun rappel.")
    ref = ref_in(words or "")
    if ref is not None:
        found = [r for r in pending if r.id.hex.startswith(ref)]
    elif words is None or this_one(words):
        came = [r for r in pending if r.due_at <= _now()]
        found = came or pending  # « c'est fait »: the one that has just rung
    else:
        found = [r for r in pending if holds_words(said_words(words), [r.text])]
    if len(found) == 1:
        return found[0]
    return ask_for(
        "Quel rappel ?",
        rappels=[
            {"rappel": r.text, "quand": when(r.due_at), "reference": ref_of(r.id)}
            for r in (found or pending)[:10]
        ],
    )


def change_reminder(ask: Asker, args: arg.ReminderChange) -> ToolOut:
    found = _which(ask, args.which)
    if isinstance(found, ToolOut):
        return found
    text = found.text
    if args.cancel:
        remove(ask.db, ask.user, found.id)
        return ToolOut(ok=True, facts={"fait": f"Rappel supprimé : « {text} »"})
    if args.done:
        finish(ask.db, ask.user, found.id)
        return ToolOut(ok=True, facts={"fait": f"C'est noté comme fait : « {text} »"})
    try:
        here = found.due_at.astimezone(PARIS)
        # « plutôt mardi » keeps its hour
        clock = args.time or (here.time() if args.day is not None else None)
        at = _at(args.day, clock, args.in_minutes)
    except NotADate as exc:
        return ask_for(str(exc))
    found.due_at, found.sent_at = at, None
    ask.db.commit()
    return ToolOut(ok=True, facts={"fait": f"Je vous le rappelle {_in_words(at)} : « {text} »"})


# ---------- the e-mail ---------------------------------------------------------------------


def send_due(db: Session, mailer: Mailer) -> int:
    """Every five minutes, for every company: those whose time has come, each once."""
    now = _now()
    base = get_settings().app_base_url.rstrip("/")
    sent = 0
    while True:
        row = db.execute(
            select(AssistantReminder, User)
            .join(User, User.id == AssistantReminder.user_id)
            .join(Organization, Organization.id == AssistantReminder.org_id)
            .where(
                AssistantReminder.due_at <= now,
                AssistantReminder.due_at > now - LATE,
                AssistantReminder.sent_at.is_(None),
                AssistantReminder.done_at.is_(None),
                User.email_verified_at.is_not(None),
                Organization.suspended_at.is_(None),
                Organization.modules.contains(["assistant"]),
            )
            .order_by(AssistantReminder.due_at, AssistantReminder.id)
            .limit(1)
            .with_for_update(of=AssistantReminder, skip_locked=True)
        ).first()
        if row is None:
            return sent
        reminder, user = row
        reminder.sent_at = now  # first: a failure is not tried again every five minutes
        link = f"\n\nLa fiche : {base}{reminder.href}" if reminder.href else ""
        message = Email(
            to=user.email,
            subject=f"Rappel : {reminder.text}",
            body=f"Bonjour,\n\nVous m'avez demandé de vous le rappeler :\n\n{reminder.text}{link}"
            f"\n\nPilao : {base}/accueil",
        )
        db.commit()
        sent += send_quietly(mailer, message)
