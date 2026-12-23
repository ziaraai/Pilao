"""A written question (ADR-069): the model picks a tool and the words to give it, Pilao does the
work with the rights of the person, the model says it in a sentence. Eight tools at most, and no
figure of the model's own: it is asked again once, then replaced by a plain sentence."""

import json
import uuid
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

from app.ai import llm
from app.ai.prompts import load_prompt
from app.core.errors import ApiError
from app.db.models import AssistantEntry
from app.domain.assistant import (
    days_named,
    long_day,
    ref_of,
    screen_of,
    storable,
    unknown_figures,
)
from app.domain.live import OWN_TONGUE, TONGUES
from app.schemas.assistant import AnswerOut, CardOut, ToolOut
from app.services.assistant import consent, journal, tools
from app.services.assistant.asker import Asker
from app.services.company_word import tagless
from app.services.crm_search import by_kind

TASK = "assistant"
MAX_TOOLS = 8  # a dossier: read it, search its pieces, search again with other words
HISTORY = 12  # entries of the conversation given again: about the last three questions
FACTS_KEPT = 3000  # characters of an earlier result: enough for its references
ARGS_KEPT = 1000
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
        "company",
        "list",
        "planning",
        "to_do",
        "figures",
        "hours",
        "stock",
        "price_list",
    }
)
_ONLY_LOOKS = _LOOKS | {"find", "open_page", "open_file"}


def changed(entries: list[AssistantEntry], answer: uuid.UUID) -> bool:
    """What was asked before this answer wrote something: the pages open are out of date."""
    wrote = False
    for e in entries:
        if e.kind == "user":
            wrote = False
        wrote = wrote or (e.kind == "tool" and e.ok is True and e.tool not in _ONLY_LOOKS)
        if e.id == answer:
            return wrote
    return False


class Step(BaseModel):
    """What the model gives at each turn: a tool to call, or its answer."""

    model_config = ConfigDict(extra="ignore")

    tool: str | None = Field(default=None, max_length=50)
    args: dict[str, Any] = {}
    answer: str | None = Field(default=None, max_length=1500)
    open: bool = False

    @field_validator("tool", "args", "answer", mode="before")
    @classmethod
    def _plain(cls, value: object, info: ValidationInfo) -> object:
        return {} if value is None and info.field_name == "args" else storable(value)

    @field_validator("open", mode="before")
    @classmethod
    def _open(cls, value: object) -> object:
        return bool(value)

    @model_validator(mode="after")
    def _one(self) -> "Step":
        self.tool = (self.tool or "").strip() or None
        self.answer = (self.answer or "").strip() or None
        if self.tool is None and self.answer is None:
            raise ValueError('il faut "tool" ou "answer"')
        return self


def _data(value: object) -> str:
    """Facts for the model: what someone typed in a record cannot open nor close a tag."""
    return tagless(json.dumps(value, ensure_ascii=False))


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
            lines.append(f"La personne : {tagless(e.text or '')}")
        elif journal.readable(ask.user, e.text or ""):
            lines.append(f"Vous : {tagless(e.text or '')}")
    return "\n".join(lines) or "(début de la conversation)"


def _page(ask: Asker, page: str | None) -> str:
    """The record of the open screen, with its reference: « ce chantier »."""
    found = screen_of(page)
    kind = next((k for k in ask.kinds if found is not None and k == found[0]), None)
    if found is None or kind is None:
        return "(aucune)"
    item = next((i for i in by_kind(ask.db, kind, "") if str(i.id) == found[1]), None)
    if item is None:
        return "(aucune)"
    return tagless(f"{item.title} ({item.detail}), référence {ref_of(item.id)}")


def _messages(
    ask: Asker, text: str, page: str | None, before: list[AssistantEntry]
) -> tuple[list[dict[str, Any]], str]:
    prompt = load_prompt(TASK)
    declared = [t.model_dump() for t in tools.declarations(ask)]
    system, user = prompt.render(
        language=TONGUES[ask.tongue].spoken,
        company=tagless(ask.org.name),
        person=tagless(ask.user.full_name or ""),
        today=long_day(ask.today) or "",
        days=json.dumps(days_named(ask.today), ensure_ascii=False),
        tools="\n".join(json.dumps(t, ensure_ascii=False) for t in declared),
        page=_page(ask, page),
        history=_history(ask, before),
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
        if out.ok and out.open and (name not in _LOOKS or wanted):
            return out.open
    return None


def _plain(used: list[tuple[str, ToolOut]]) -> str:
    """The answer when the model gives none that holds: what Pilao knows for sure."""
    if not used:
        return NOT_FOUND
    last = used[-1][1]
    if last.ok:
        return FOUND
    asked = last.facts.get("a_demander") or last.facts.get("probleme") or NOT_FOUND
    return " ".join(asked) if isinstance(asked, list) else str(asked)


def _asks(ask: Asker, used: list[tuple[str, ToolOut]]) -> str | None:
    """What waits for a yes is asked in Pilao's own words, after what was just done; in another
    language, the model says it."""
    wording = consent.question(used[-1][1]) if used and ask.tongue == OWN_TONGUE else None
    if wording is None:
        return None
    done = [str(out.facts["fait"]) for _, out in used if out.ok and out.facts.get("fait")]
    return " ".join([*done, wording])


def _think(
    ask: Asker,
    messages: list[dict[str, Any]],
    version: str,
    words: list[str],
    allowed: AssistantEntry | None,
) -> tuple[str, bool, list[tuple[str, ToolOut]]]:
    used: list[tuple[str, ToolOut]] = []
    corrected = False

    def run(tool: str, args: dict[str, Any], who: Asker = ask) -> str | None:
        ask.before("tool")
        out = tools.used(who, tool, args)
        used.append((tool, out))
        result = _data({"ok": out.ok, **out.facts})
        words.append(result)
        step = Step(tool=tool, args=args).model_dump_json(exclude_none=True)
        messages.append({"role": "assistant", "content": step})
        messages.append(
            {"role": "user", "content": f"<donnees outil={tool!r}>\n{result}\n</donnees>"}
        )
        return _asks(ask, used)

    if allowed is not None and allowed.tool:  # « oui »: done at once, then told by the model
        # « ce devis » is the one shown under the question, whatever screen is open since
        asked = run(allowed.tool, dict(allowed.args or {}), replace(ask, page=None))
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
            ).data
        except llm.LlmError as exc:
            if used:  # its work is done: shown without a sentence
                return _plain(used), False, used
            known = isinstance(exc, llm.LlmNotConfigured | llm.LlmBudgetExceeded)
            message = str(exc) if known else UNAVAILABLE
            raise ApiError(503, "assistant_unavailable", message) from exc
        if step.tool is not None:
            if len(used) == MAX_TOOLS:
                return _plain(used), False, used
            asked = run(step.tool, step.args)
            if asked is not None:
                return asked, False, used
            continue
        messages.append({"role": "assistant", "content": step.model_dump_json(exclude_none=True)})
        answer = step.answer or ""
        invented = unknown_figures(answer, words)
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


def answer(ask: Asker, text: str, conversation_id: uuid.UUID | None, page: str | None) -> AnswerOut:
    talk = (
        journal.get(ask.db, ask.user, conversation_id)
        if conversation_id is not None
        else journal.start(ask.db, ask.user, "text")
    )
    before = journal.entries(ask.db, talk)
    pending = journal.unanswered(before)
    again = pending is not None and pending.text == text
    if again:  # « Réessayer » after a failure: the question is in the journal already. What its
        # tools did before the failure stays: a draft is not made twice
        before = [e for e in before if e is not pending]
    said = [e.text or "" for e in before if e.kind == "user"]
    ask = replace(ask, talk=talk, page=page, said=(*said, text))
    messages, version = _messages(ask, text, page, before)
    history = str(messages[1]["content"])  # what was said before, the question, the open screen
    if not again:
        journal.asked(ask.db, talk, text)
    sentence, wanted, used = _think(
        ask, messages, version, [history], consent.allowed(before, text)
    )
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
        changed=any(out.ok and name not in _ONLY_LOOKS for name, out in used),
    )
