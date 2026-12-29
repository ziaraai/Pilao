"""A written question (ADR-069): the model picks a tool and the words to give it, Pilao does the
work with the rights of the person, the model says it in a sentence. Eight tools at most, and no
figure of the model's own: it is asked again once, then replaced by a plain sentence."""

import json
import uuid
from collections.abc import Sequence
from dataclasses import replace
from typing import Any

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    ValidationInfo,
    field_validator,
    model_validator,
)
from sqlalchemy.orm import Session

from app.ai import llm
from app.ai.prompts import load_prompt
from app.core import runtime
from app.core.errors import ApiError
from app.core.tenancy import scope_session
from app.db.models import AssistantConversation, AssistantEntry, Bid, File, Organization, User
from app.domain.assistant import (
    chapter_in,
    days_named,
    file_of,
    long_day,
    ref_of,
    storable,
    unknown_figures,
    unknown_phones,
)
from app.domain.live import OWN_TONGUE, TONGUES
from app.platform_settings import ASSISTANT_FAST
from app.schemas.assistant import AnswerOut, CardOut, Doing, ToolOut
from app.services.assistant import (
    consent,
    follow,
    joined,
    journal,
    notes,
    place_files,
    price_acts,
    profile_files,
    quote_files,
    tools,
    web,
)
from app.services.assistant.asker import Asker, Means
from app.services.assistant.dossier import open_chapter
from app.services.assistant.records import on_screen
from app.services.company_word import tagless
from app.services.crm_search import by_kind
from app.services.documents import today_paris

TASK = "assistant"
MAX_TOOLS = 8  # a dossier: read it, search its pieces, search again with other words
HISTORY = 12  # entries of the conversation given again: about the last three questions
FACTS_KEPT = 3000  # characters of an earlier result: enough for its references
ARGS_KEPT = 1000
CHAPTER_KEPT = 6000  # of the open chapter: its words are those to change
ABOUT_KEPT = 1500  # of what the person touched there
SCREEN_KEPT = 4000  # what Pilao knows of the open screen: a question about it needs no tool
ANSWER_TOKENS = 1200
FOUND = "Voici ce que j'ai trouvé."
NOT_FOUND = "Je n'ai pas trouvé. Pouvez-vous le dire autrement ?"
UNAVAILABLE = "L'assistant est momentanément indisponible. Réessayez dans un instant."
# these only look something up: their screen opens when the person wants it. What the others did
# is shown
_LOOKS = frozenset(
    {
        "read",
        "read_tender",
        "search_tender",
        "read_chapter",
        "notices",
        "who_won",
        "company",
        "read_file",
        "list",
        "planning",
        "to_do",
        "figures",
        "hours",
        "stock",
        "price_list",
        web.TOOL,
    }
)
_OPENS = frozenset({"find", "open_page", "open_file"})
_ONLY_LOOKS = _LOOKS | _OPENS


# What takes time in the answer being made, for the page that waits: this process only
_doing: dict[uuid.UUID, Doing] = {}


def doing(talk: uuid.UUID) -> Doing | None:
    return _doing.get(talk)


def _wrote(name: str, ok: bool, facts: dict[str, Any]) -> bool:
    """``fait`` with a question: the first half is done, the rest waits for a yes."""
    return name not in _ONLY_LOOKS and (ok or "fait" in facts)


def changed(entries: list[AssistantEntry], answer: uuid.UUID) -> bool:
    """What was asked before this answer wrote something: the pages open are out of date."""
    wrote = False
    for e in entries:
        if e.kind == "user":
            wrote = False
        wrote = wrote or (e.tool is not None and _wrote(e.tool, e.ok, e.facts or {}))
        if e.id == answer:
            return wrote
    return False


class Call(BaseModel):
    """A tool, and what it is given."""

    model_config = ConfigDict(extra="ignore")

    tool: str = Field(min_length=1, max_length=50)
    args: dict[str, Any] = {}

    @field_validator("tool", "args", mode="before")
    @classmethod
    def _plain(cls, value: object, info: ValidationInfo) -> object:
        return {} if value is None and info.field_name == "args" else storable(value)


class Step(BaseModel):
    """What the model gives at each turn: a tool to call, several at once, or its answer."""

    model_config = ConfigDict(extra="ignore")

    tool: str | None = Field(default=None, max_length=50)
    args: dict[str, Any] = {}
    tools: list[Call] = []
    last: bool = False  # nothing else to do nor to say: Pilao tells what was done by itself
    answer: str | None = Field(default=None, max_length=1500)
    open: bool = False

    @field_validator("tool", "args", "answer", mode="before")
    @classmethod
    def _plain(cls, value: object, info: ValidationInfo) -> object:
        return {} if value is None and info.field_name == "args" else storable(value)

    @field_validator("tools", mode="before")
    @classmethod
    def _several(cls, value: object) -> object:
        return value or []

    @field_validator("open", "last", mode="before")
    @classmethod
    def _open(cls, value: object) -> object:
        return bool(value)

    @model_validator(mode="after")
    def _one(self) -> "Step":
        self.tool = (self.tool or "").strip() or None
        self.answer = (self.answer or "").strip() or None
        if self.tool is None and not self.tools and self.answer is None:
            raise ValueError('il faut "tool" ou "answer"')
        return self

    @property
    def calls(self) -> list[Call]:
        return self.tools or ([Call(tool=self.tool, args=self.args)] if self.tool else [])


def _data(value: object) -> str:
    """Facts for the model: what someone typed in a record cannot open nor close a tag."""
    return tagless(json.dumps(value, ensure_ascii=False))


def _files(cards: Sequence[dict[str, Any]]) -> str:
    """The files given with a question, by their references."""
    named = (f"« {c['title']} », référence {ref_of(uuid.UUID(str(c['id'])))}" for c in cards)
    return tagless(" ; ".join(named)) or "(aucun)"


def _history(ask: Asker, before: list[AssistantEntry]) -> str:
    """The last exchanges, with what the tools gave: « le deuxième » needs its reference."""
    lines = []
    for e in before[-HISTORY:]:
        if e.kind == "tool":
            facts = _data(e.facts)
            if not journal.readable(ask.user, facts):
                continue
            args = _data(e.args)
            if not journal.readable(ask.user, args):
                continue
            lines.append(f"[outil {e.tool} {args[:ARGS_KEPT]}] {facts[:FACTS_KEPT]}")
        elif e.kind == "user":
            joined = f" [fichiers joints : {_files(e.cards)}]" if e.cards else ""
            seen = journal.about_of(e)
            about = f" (à propos de « {tagless(seen)} »)" if seen else ""
            lines.append(f"La personne{about} : {tagless(e.text or '')}{joined}")
        elif journal.readable(ask.user, e.text or ""):
            lines.append(f"Vous : {tagless(e.text or '')}")
    return "\n".join(lines) or "(début de la conversation)"


def _shown_there(ask: Asker) -> str:
    """The open chapter as it is now, and what the person touched (ADR-106): « raccourcis-le »."""
    told = []
    found = on_screen(ask)
    if ask.bids and found is not None and found[0] == "bid" and chapter_in(ask.page):
        bid = ask.db.get(Bid, uuid.UUID(found[1]))
        chapter = open_chapter(ask, bid) if bid is not None else None
        if chapter is not None:
            text = tagless(chapter.content_md or "(pas encore rédigé)")[:CHAPTER_KEPT]
            told.append(f"Chapitre ouvert à l'écran : « {tagless(chapter.title)} »\n{text}")
    if ask.about:
        words = " ".join(ask.about.split())[:ABOUT_KEPT]
        told.append(f"Ce que la personne montre : « {tagless(words)} »")
    return "".join(f"\n\n{one}" for one in told)


def _page(ask: Asker, page: str | None) -> str:
    """The record of the open screen, with its reference: « ce chantier »."""
    found = on_screen(replace(ask, page=page))
    kind = next((k for k in ask.kinds if found is not None and k == found[0]), None)
    if found is None or kind is None:
        return "(aucune)"
    item = next((i for i in by_kind(ask.db, kind, "") if str(i.id) == found[1]), None)
    if item is None:
        return "(aucune)"
    reference = ref_of(item.id)
    name = "read_tender" if kind == "bid" else "read"
    known = tools.run(ask, name, {"what": reference} | ({} if kind == "bid" else {"kind": kind}))
    facts = _data(known.facts)[:SCREEN_KEPT] if known.ok else ""
    shown = file_of(page)
    file = ask.db.get(File, shown) if shown else None
    name = f"{item.title} ({item.detail})" + (f", fichier ouvert : {file.filename}" if file else "")
    return f"{tagless(name)}, référence {reference}\n{facts}".strip()


def _messages(
    ask: Asker,
    text: str,
    page: str | None,
    before: list[AssistantEntry],
    files: list[CardOut],
) -> tuple[list[dict[str, Any]], str]:
    prompt = load_prompt(TASK)
    system, user = prompt.render(
        language=TONGUES[ask.tongue].spoken,
        company=tagless(ask.org.name),
        person=tagless(ask.user.full_name or ""),
        today=long_day(ask.today) or "",
        days=json.dumps(days_named(ask.today), ensure_ascii=False),
        tools=tools.written(ask),
        page=_page(ask, page) + _shown_there(ask),
        history=_history(ask, before),
        memory=notes.told(ask.db, ask.user),
        files=joined.described(ask, files),
        question=tagless(text),
    )
    return [
        {"role": "system", "content": system},
        {"role": "user", "content": user},
    ], prompt.version


def _shown(used: list[tuple[str, ToolOut]]) -> list[CardOut]:
    """The records under the answer: those of the tools that worked, else the choices."""
    worked = [out for _, out in used if out.ok]
    chosen = worked or [out for _, out in used][-1:]
    cards = {(c.kind, c.id): c for out in chosen for c in out.cards}
    return list(cards.values())[:10]


def _screen(used: list[tuple[str, ToolOut]], wanted: bool) -> str | None:
    for name, out in reversed(used):
        half = "fait" in out.facts  # written, and shown while the next step waits for a yes
        if (out.ok or half) and out.open and (name not in _LOOKS or wanted):
            return out.open
    return None


def _plain(used: list[tuple[str, ToolOut]]) -> str:
    """The answer when the model gives none that holds: what Pilao knows for sure."""
    if not used:
        return NOT_FOUND
    last = used[-1][1]
    if last.ok:  # what the Internet says is told as it is; a record is on the screen
        return str(last.facts.get("trouve") or FOUND)
    asked = last.facts.get("a_demander") or last.facts.get("probleme") or NOT_FOUND
    words = asked if isinstance(asked, list) else [asked]
    return " ".join(str(w) for w in (last.facts.get("fait"), *words) if w)


def _asks(ask: Asker, used: list[tuple[str, ToolOut]]) -> str | None:
    """What waits for a yes is asked in Pilao's own words, after what was just done; in another
    language, the model says it."""
    wording = consent.question(used[-1][1]) if used and ask.tongue == OWN_TONGUE else None
    if wording is None:
        return None
    done = [str(out.facts["fait"]) for _, out in used if out.facts.get("fait")]
    return " ".join([*done, wording])


# in what a tool gave: something to ask or to have checked, that only the model words
_STILL_TO_SAY = (
    "a_demander",
    "a_verifier",
    "lignes_sans_prix",
    "il_manque_pour_l_emettre",
)


def _own_words(ask: Asker, used: list[tuple[str, ToolOut]], before: int) -> str | None:
    """What was just done (the tools after ``before``), said by Pilao without asking the model
    for a sentence: half the wait. None when something is left to say, or in another language."""
    done = used[before:]
    if ask.tongue != OWN_TONGUE:
        return None
    if [name for name, _ in used] == [web.TOOL]:  # nothing else was asked
        return web.told(used[0][1])
    if any(name == web.TOOL for name, _ in used):
        return None  # what was found on the Internet: the person is told where it comes from
    if all(name in _OPENS for name, _ in done) and any(name in _LOOKS for name, _ in used[:before]):
        return None  # read first, then opened: what was read is the answer
    said = []
    for name, out in done:
        facts = out.facts
        if not out.ok or any(facts.get(k) for k in _STILL_TO_SAY):
            return None
        if facts.get("fait"):
            parts = [facts.get(k) for k in ("fait", "a_savoir", "source", "credits")]
            said += [p if p[-1] in ".!?…" else f"{p}." for p in map(str, filter(None, parts))]
        elif name in _OPENS and out.open:
            shown = facts.get("fichier_ouvert") or (out.cards[0].title if out.cards else "")
            said.append(f"C'est ouvert : {shown}." if shown else "C'est ouvert.")
            said += [str(facts["a_savoir"])] if facts.get("a_savoir") else []
        else:
            return None
    return " ".join(said) or None


def _think(
    ask: Asker,
    messages: list[dict[str, Any]],
    version: str,
    words: list[str],
    allowed: AssistantEntry | None,
) -> tuple[str, bool, list[tuple[str, ToolOut]]]:
    """The answer, whether its screen opens, and what each tool gave."""
    try:
        return _steps(ask, messages, version, words, allowed)
    finally:
        if ask.talk is not None:
            _doing.pop(ask.talk.id, None)


def _steps(
    ask: Asker,
    messages: list[dict[str, Any]],
    version: str,
    words: list[str],
    allowed: AssistantEntry | None,
) -> tuple[str, bool, list[tuple[str, ToolOut]]]:
    used: list[tuple[str, ToolOut]] = []
    corrected = False

    def now(step: Doing) -> None:
        if ask.talk is not None:
            _doing[ask.talk.id] = step

    def run(calls: list[Call], who: Asker = ask) -> str | None:
        """What each tool gives, until one does not work: the next ones may need it."""
        given = []
        for n, call in enumerate(calls, start=1):
            ask.before("tool")
            if call.tool == web.TOOL:
                now("web")
            out = tools.used(who, call.tool, call.args)
            used.append((call.tool, out))
            now("reading")
            result = _data({"ok": out.ok, **out.facts})
            words.append(result)
            given.append(f"<donnees outil={call.tool!r}>\n{result}\n</donnees>")
            asked = _asks(ask, used)
            if asked is not None:
                return asked
            if not out.ok and calls[n:]:
                given.append("Pas encore fait : " + ", ".join(c.tool for c in calls[n:]) + ".")
                break
        step = Step(tools=calls) if len(calls) > 1 else Step(**calls[0].model_dump())
        said = step.model_dump_json(exclude_defaults=True)
        messages.append({"role": "assistant", "content": said})
        messages.append({"role": "user", "content": "\n".join(given)})
        return None

    if allowed is not None and allowed.tool:  # « oui »: done at once, then told by the model
        # « ce devis » is the one shown under the question, whatever screen is open since
        tool, args = consent.deed(allowed)
        asked = run([Call(tool=tool, args=args)], replace(ask, page=None))
        if asked is not None:
            return asked, False, used
    while True:
        ask.before("think")
        try:
            step = llm.complete(
                ask.db,
                org_id=ask.org.id,
                task=TASK,
                messages=messages,
                response_model=Step,
                prompt_version=version,
                max_tokens=ANSWER_TOKENS,
                effort="low" if runtime.effective(ASSISTANT_FAST) else None,
                again=True,
            ).data
        except llm.LlmError as exc:
            if used:  # its work is done: shown without a sentence
                return _plain(used), False, used
            known = isinstance(exc, llm.LlmNotConfigured | llm.LlmBudgetExceeded)
            message = str(exc) if known else UNAVAILABLE
            raise ApiError(503, "assistant_unavailable", message) from exc
        if step.calls:
            before = len(used)
            if before == MAX_TOOLS:
                return _plain(used), False, used
            asked = run(step.calls[: MAX_TOOLS - before])
            if asked is not None:
                return asked, False, used
            told = _own_words(ask, used, before) if step.last else None
            if told is not None:
                return told, False, used
            continue
        messages.append({"role": "assistant", "content": step.model_dump_json(exclude_none=True)})
        answer = step.answer or ""
        invented = unknown_figures(answer, words) + unknown_phones(answer, words)
        if not invented:
            return answer, step.open, used
        if corrected:
            return _plain(used), step.open, used
        corrected = True
        messages.append(
            {
                "role": "user",
                "content": f"Ces chiffres ne viennent pas de Pilao : {', '.join(invented)}. "
                "Refais ta réponse avec les seuls chiffres rendus par les outils, recopiés "
                "tels quels, ou sans chiffre.",
            }
        )


def _unplaced(
    ask: Asker, files: list[CardOut], used: list[tuple[str, ToolOut]], sentence: str
) -> list[str]:
    """A file given is never left without a word: neither taken by a tool nor asked about, what
    it looks like decides."""
    if "?" in sentence:
        return []
    taken = {ref for _, out in used for ref in place_files.taken(out)}
    left = [ref for ref in (ref_of(c.id) for c in files) if ref not in taken]
    if not left:
        return []
    quotes = [ref_of(c.id) for c in files if c.kind == quote_files.FILE]
    others = [ref for ref in left if ref not in quotes]
    calls: list[tuple[str, dict[str, Any]]] = [
        (quote_files.TOOL, {"file": ref}) for ref in left if ref in quotes
    ]
    calls += [(place_files.TOOL, {"files": others})] if others else []
    told = []
    for name, args in calls:
        out = tools.used(ask, name, args)
        used.append((name, out))
        told.append(str(out.facts.get("fait", "")) if out.ok else _plain(used))
    return told


def _same_files(question: AssistantEntry, given: list[CardOut]) -> bool:
    """« Réessayer » gives the same files, or none; another file is another question."""
    return not given or {str(c.id) for c in given} == {str(c["id"]) for c in question.cards}


def answer(
    ask: Asker,
    text: str,
    conversation_id: uuid.UUID | None,
    page: str | None,
    files: Sequence[uuid.UUID] = (),
    about: str | None = None,
) -> AnswerOut:
    given = quote_files.given(ask, files)
    talk = (
        journal.get(ask.db, ask.user, conversation_id)
        if conversation_id is not None
        else journal.start(ask.db, ask.user, "text")
    )
    before = journal.entries(ask.db, talk)
    again = journal.unanswered(before)
    if again is not None and (again.text != text or not _same_files(again, given)):
        again = None
    if again is not None:  # « Réessayer » after a failure: the question is in the journal already.
        # What its tools did before the failure stays: a draft is not made twice
        before = [e for e in before if e is not again]
        given = [CardOut.model_validate(c) for c in again.cards]
    said = [e.text or "" for e in before if e.kind == "user"]
    # a price they asked to be remembered is one they said
    known = [n.text for n in notes.all_of(ask.db, ask.user)]
    ask = replace(ask, talk=talk, page=page, about=about, said=(*known, *said, text))
    messages, version = _messages(ask, text, page, before, given)
    history = str(messages[1]["content"])  # what was said before, the question, the open screen
    if again is None:
        journal.asked(ask.db, talk, text, given, about)
    sentence, wanted, used = _think(
        ask, messages, version, [history], consent.allowed(before, text)
    )
    sentence = " ".join([sentence, *_unplaced(ask, given, used, sentence)])
    ask.before("answer")
    screen = _screen(used, wanted)
    cards = _shown(used)
    entry = journal.answered(ask.db, talk, sentence, cards, screen)
    return AnswerOut(
        conversation_id=talk.id,
        id=entry.id,
        text=sentence,
        open=screen,
        cards=cards,
        pending=any(out.follows for _, out in used),
        changed=any(_wrote(name, out.ok, out.facts) for name, out in used),
    )


def resume(db: Session, work: uuid.UUID, means: Means) -> None:
    """A reading is over (a quote, a price file, surfaces): its tool goes on with what was asked
    in this conversation, with the rights of today, and Pilao tells what comes of it. It never
    says yes for the person: what leaves, what costs, and any doubt, is asked."""
    for entry in follow.waited(db, work):
        scope_session(db, entry.org_id)
        talk = db.get_one(AssistantConversation, entry.conversation_id)
        user = db.get_one(User, talk.user_id)
        org = db.get_one(Organization, talk.org_id)
        ask = Asker(db, org, user, means, talk, today_paris())
        name, args = entry.tool or "", dict(entry.args or {})
        if name == place_files.TOOL:
            args = place_files.once_read(ask, work, args)
        elif name == profile_files.TOOL:
            args = profile_files.once_read(ask, work, args)
        elif name == quote_files.TOOL:  # by its reference: another file may have been given since
            args = {"file": ref_of(work)}
        elif args.get("step") in price_acts.READINGS:
            del args["step"]  # it is read
        out = tools.used(ask, name, args)
        used = [(name, out)]
        text = _asks(ask, used) or _own_words(ask, used, 0) or _plain(used)
        shown = {c.href for c in out.cards}
        cards = [c.model_dump(mode="json") for c in out.cards]
        follow.told(db, entry, work, text, cards, None if out.open in shown else out.open)
        db.commit()
