"""The visits of the planning, moved, cancelled or added when the person says so (ADR-077): the
one the words name, or the question of which one."""

import uuid
from datetime import date, time, timedelta

from app.domain.assistant import ref_in, ref_of
from app.domain.crm import matches, normalize_name
from app.schemas.assistant import ToolOut
from app.schemas.crm_execution import VisitDetailOut, VisitIn, VisitOut
from app.schemas.crm_search import SearchKind
from app.services import crm_projects, crm_visits
from app.services.assistant import arguments as arg
from app.services.assistant.asker import Asker
from app.services.assistant.facts import Facts, visit_facts
from app.services.assistant.records import one_of

AHEAD = timedelta(days=45)  # « le passage de Dupont », without its day: the next ones
BEHIND = timedelta(days=7)
SHOWN = 8
WORDS_ONLY = {"passage", "visite", "chantier", "contrat", "client", "chez", "le", "la", "de", "du"}


def _named(visit: VisitOut, what: str) -> bool:
    words = [w for w in normalize_name(what).split() if w not in WORDS_ONLY]
    texts = [visit.client_name, visit.title, visit.address or ""]
    return not words or matches(" ".join(words), texts)


def _found(ask: Asker, args: arg.VisitStep) -> list[VisitOut] | ToolOut:
    person = one_of(ask, args.person, ["agent"]) if args.person else None
    if isinstance(person, ToolOut):
        return person
    start = args.day or (ask.today - BEHIND if args.step in ("done", "restore") else ask.today)
    end = args.day or ask.today + AHEAD
    visits = crm_visits.list_visits(ask.db, start, end, agent_id=person.id if person else None)
    ref = ref_in(args.what) if args.what else None
    if ref is not None:
        return [v for v in visits if v.id.hex.startswith(ref)]
    wanted = "cancelled" if args.step == "restore" else "planned"
    found = [v for v in visits if v.status == wanted]
    return [v for v in found if args.what is None or _named(v, args.what)]


def visit_named(
    ask: Asker, what: str | None, day: date | None, person: str | None
) -> VisitOut | ToolOut:
    """The one visit the words name, done or to come (never a cancelled one)."""
    if what is None and day is None and person is None:
        return ToolOut(ok=False, facts={"a_demander": "Quel passage : quel client, quel jour ?"})
    who = one_of(ask, person, ["agent"]) if person else None
    if isinstance(who, ToolOut):
        return who
    start, end = day or ask.today - BEHIND, day or ask.today + AHEAD
    visits = crm_visits.list_visits(ask.db, start, end, agent_id=who.id if who else None)
    ref = ref_in(what) if what else None
    found = [
        v
        for v in visits
        if v.status != "cancelled"
        and (v.id.hex.startswith(ref) if ref else what is None or _named(v, what))
    ]
    return found[0] if len(found) == 1 else _which(found)


def agents_named(ask: Asker, names: list[str]) -> list[uuid.UUID] | ToolOut:
    ids = []
    for name in names:
        item = one_of(ask, name, ["agent"])
        if isinstance(item, ToolOut):
            return item
        ids.append(item.id)
    return ids


def _screen(day: date, visit_id: uuid.UUID) -> str:
    monday = day - timedelta(days=day.weekday())
    return f"/crm/planning?vue=semaine&semaine={monday.isoformat()}&passage={visit_id}"


def told_visit(visit: VisitOut | VisitDetailOut, text: str) -> ToolOut:
    facts: Facts = {"fait": text, "passage": visit_facts(visit)}
    return ToolOut(ok=True, facts=facts, open=_screen(visit.day, visit.id))


def _which(found: list[VisitOut]) -> ToolOut:
    if not found:
        return ToolOut(
            ok=False,
            facts={"a_demander": "Aucun passage trouvé : demandez le client et le jour."},
        )
    rows = [{"ref": ref_of(v.id), **visit_facts(v)} for v in found[:SHOWN]]
    return ToolOut(
        ok=False,
        facts={
            "a_demander": "Plusieurs passages correspondent : demandez lequel.",
            "nombre": len(found),
            "plusieurs": rows,
        },
    )


def add_to(
    ask: Asker,
    kind: SearchKind,
    record_id: uuid.UUID,
    day: date,
    start: time,
    minutes: int,
    agents: list[uuid.UUID],
) -> ToolOut:
    data = VisitIn(day=day, start_time=start, duration_minutes=minutes, agent_ids=agents)
    if kind == "project":
        visit = crm_projects.add_project_visit(ask.db, ask.user, record_id, data)
    else:
        visit = crm_visits.add_contract_visit(ask.db, ask.user, record_id, data)
    text = "Passage ajouté." if agents else "Passage ajouté, encore sans agent."
    return told_visit(visit, text)


def _add(ask: Asker, args: arg.VisitStep) -> ToolOut:
    day = args.new_day or args.day
    if args.what is None or day is None or args.new_time is None or args.minutes is None:
        missing = [
            text
            for text, value in (
                ("pour quel chantier ou contrat", args.what),
                ("quel jour", day),
                ("à quelle heure", args.new_time),
                ("pour combien de temps", args.minutes),
            )
            if value is None
        ]
        return ToolOut(ok=False, facts={"a_demander": "Ce passage : " + ", ".join(missing) + " ?"})
    item = one_of(ask, args.what, ["project", "contract"])
    if isinstance(item, ToolOut):
        return item
    names = args.agents or ([args.person] if args.person else [])
    agents = agents_named(ask, names)
    if isinstance(agents, ToolOut):
        return agents
    return add_to(ask, item.kind, item.id, day, args.new_time, args.minutes, agents)


def change_visit(ask: Asker, args: arg.VisitStep) -> ToolOut:
    if args.step == "add":
        return _add(ask, args)
    if args.what is None and args.day is None and args.person is None:
        return ToolOut(ok=False, facts={"a_demander": "Quel passage : quel client, quel jour ?"})
    found = _found(ask, args)
    if isinstance(found, ToolOut):
        return found
    if len(found) != 1:
        return _which(found)
    visit = found[0]
    if args.step != "move":
        status, text = {
            "cancel": ("cancelled", "Passage annulé."),
            "restore": ("planned", "Passage rétabli."),
            "done": ("done", "Passage noté comme fait."),
        }[args.step]
        return told_visit(crm_visits.set_status(ask.db, ask.user, visit.id, status), text)
    agents = agents_named(ask, args.agents) if args.agents else [a.agent_id for a in visit.agents]
    if isinstance(agents, ToolOut):
        return agents
    moved = VisitIn(
        day=args.new_day or visit.day,
        start_time=args.new_time or visit.start_time,
        duration_minutes=args.minutes or visit.duration_minutes,
        agent_ids=agents,
        office_note=visit.office_note,
    )
    before = VisitIn(
        day=visit.day,
        start_time=visit.start_time,
        duration_minutes=visit.duration_minutes,
        agent_ids=[a.agent_id for a in visit.agents],
        office_note=visit.office_note,
    )
    if moved == before:
        return ToolOut(
            ok=False, facts={"a_demander": "Quel nouveau jour, quelle heure ou quel agent ?"}
        )
    return told_visit(crm_visits.move_visit(ask.db, ask.user, visit.id, moved), "Passage modifié.")
