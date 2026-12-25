"""A search on the Internet for the assistant (ADR-088).

OpenRouter gives any model a tool that searches: the model of this task (« Recherche sur
Internet » in the administration) asks it, reads the pages and answers in a few sentences. It is
given the question alone, never the conversation nor anything of the company: the pages it reads
were written by anyone, and what it answers is only ever a text and links.

An answer that comes from no page is dropped: it would be the model's memory.
"""

import time
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from functools import lru_cache
from typing import Any

import httpx
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.ai import llm
from app.ai.prompts import load_prompt
from app.ai.route import Refused, post, shown
from app.core import runtime
from app.core.config import get_settings
from app.db.models import AiCall
from app.domain.assistant import long_day
from app.domain.deadlines import PARIS
from app.domain.web import Site, plain, sites, tidy
from app.platform_settings import WEB_SEARCH

TASK = "web_search"
CHECK = "web_search_check"  # the trial from the administration: no company
PROMPT = "recherche_internet"
TIMEOUT_SECONDS = 60  # a few searches and their reading
ANSWER_TOKENS = 700
TOOL = "openrouter:web_search"
UNAVAILABLE = "La recherche sur Internet est momentanément indisponible."


class DailyLimit(llm.LlmError):
    pass


@dataclass(frozen=True)
class Found:
    text: str  # empty: nothing found
    sites: list[Site]
    euros: float


@lru_cache
def _http() -> httpx.Client:
    return httpx.Client(timeout=TIMEOUT_SECONDS)


def available() -> bool:
    on = bool(runtime.effective(WEB_SEARCH))
    return on and bool(runtime.api_key()) and bool(runtime.model_for_task(TASK))


def _tool() -> dict[str, Any]:
    return {
        "type": TOOL,
        "parameters": {
            "engine": get_settings().web_search_engine,
            "max_results": 5,
            "max_uses": 3,  # other words when the first ones give nothing
            "max_characters": 2500,  # of each page: enough for an address or a rule
            "user_location": {"type": "approximate", "country": "FR", "timezone": "Europe/Paris"},
        },
    }


def _count(usage: dict[str, Any], key: str) -> int:
    value = usage.get(key)
    return value if isinstance(value, int) and value > 0 else 0


def _dollars(usage: dict[str, Any]) -> float:
    """The whole price, the searches included; else what the searches cost."""
    cost = usage.get("cost")
    if isinstance(cost, int | float) and cost > 0:
        return float(cost)
    details = usage.get("server_tool_use_details") or usage.get("server_tool_use") or {}
    made = _count(details, "web_search_requests") if isinstance(details, dict) else 0
    return max(made, 1) * get_settings().web_search_usd


def _ask(db: Session, org_id: uuid.UUID | None, task: str, model: str, question: str) -> Found:
    s = get_settings()
    prompt = load_prompt(PROMPT)
    today = datetime.now(PARIS).date()
    system, user = prompt.render(today=long_day(today) or "", question=tidy(question))
    body = {
        "model": model.removeprefix(s.llm_catalogue_prefix),
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        "tools": [_tool()],
        "max_tokens": ANSWER_TOKENS + s.llm_reasoning_tokens,
        "usage": {"include": True},
    }
    began, t_in, t_out, euros = time.monotonic(), 0, 0, 0.0
    try:
        res = post(_http(), "/chat/completions", body)
        try:
            data = res.json()
            if "error" in data:  # refused after it began: still a 200
                raise Refused(str(data["error"].get("message")))
            usage = data.get("usage") or {}
            t_in, t_out = _count(usage, "prompt_tokens"), _count(usage, "completion_tokens")
            euros = _dollars(usage) * s.usd_eur_rate
            said = data["choices"][0]["message"]
            text, notes = said.get("content"), said.get("annotations")
        except (ValueError, KeyError, IndexError, TypeError, AttributeError):
            raise Refused("réponse illisible") from None
        if not isinstance(text, str) or not text.strip():
            raise Refused("réponse vide")
    except Refused as exc:
        reason = shown(exc)
        llm.journal(
            db, org_id, None, task, model, prompt.version, t_in, t_out, euros, began, reason
        )
        raise llm.LlmProviderError(reason if task == CHECK else UNAVAILABLE) from None
    llm.journal(db, org_id, None, task, model, prompt.version, t_in, t_out, euros, began, None)
    pages = sites(text, notes)
    return Found(plain(text) if pages else "", pages, euros)


def _ensure_daily(db: Session, org_id: uuid.UUID) -> None:
    limit = get_settings().web_search_daily_per_org
    start = datetime.now(PARIS).replace(hour=0, minute=0, second=0, microsecond=0)
    made = db.scalar(
        select(func.count(AiCall.id)).where(
            AiCall.org_id == org_id,
            AiCall.task == TASK,
            AiCall.created_at >= start.astimezone(UTC),
        )
    )
    if (made or 0) >= limit:
        raise DailyLimit(
            f"Les {limit} recherches sur Internet de la journée sont faites. "
            "Elles reprennent demain."
        )


def search(db: Session, org_id: uuid.UUID, question: str) -> Found:
    """What the Internet says, with its sites. Raises ``llm.LlmError``."""
    if not available():
        raise llm.LlmNotConfigured("La recherche sur Internet n'est pas activée.")
    llm.ensure_budget(db, org_id)
    _ensure_daily(db, org_id)
    return _ask(db, org_id, TASK, llm.model_for(TASK), question)


def trial(db: Session, model: str, question: str) -> Found:
    """The same for the operator: with the provider's own reason when it refuses."""
    return _ask(db, None, CHECK, model, question)
