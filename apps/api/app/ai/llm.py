"""The single entry point for language-model calls (CLAUDE.md §3).

* the model is chosen per *task* from configuration (``LLM_MODEL_*``);
* structured output is validated by a Pydantic model: on failure, ONE corrective retry,
  then an explicit error (never a half-parsed result);
* every attempt is journaled in ``ai_calls`` (task, model, tokens, cost, latency);
* a monthly budget per organization stops runaway costs.

Note: this module commits the session after journaling, so that failed attempts survive a
later rollback. Call it when the session holds no uncommitted work you want to keep atomic.
"""

import json
import os
import re
import threading
import time
import uuid
from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.ai.routing import effort_choice, provider_routing
from app.core import runtime
from app.core.config import get_settings
from app.db.models import AiCall
from app.platform_settings import TASK_MODELS  # task -> its server setting (re-exported)


class LlmError(Exception):
    """Base class: the message is safe to show to the user."""


class LlmNotConfigured(LlmError):
    pass


class LlmBudgetExceeded(LlmError):
    pass


class LlmProviderError(LlmError):
    pass


class LlmInvalidOutput(LlmError):
    pass


class LlmTruncated(Exception):  # internal signal: never leaves this module
    """The answer hit the length limit: billed, but unusable as is."""

    def __init__(self, content: str, t_in: int, t_out: int, cost: float) -> None:
        super().__init__("answer truncated at the length limit")
        self.content, self.t_in, self.t_out, self.c = content, t_in, t_out, cost


@dataclass(frozen=True)
class LlmResult[T: BaseModel]:
    data: T
    raw: dict[str, Any]
    model: str
    prompt_version: str | None
    input_tokens: int
    output_tokens: int
    cost_eur: float


def warm_up() -> None:
    """Load the AI library now: about two seconds, otherwise paid by the first call. With the
    prices it ships: nothing is downloaded, and no thread is left behind."""
    os.environ.setdefault("LITELLM_LOCAL_MODEL_COST_MAP", "True")
    import litellm  # noqa: F401


def model_for(task: str) -> str:
    if task not in TASK_MODELS:
        raise LlmError(f"unknown AI task: {task}")
    model = runtime.model_for_task(task)  # the administration's model, else the server's
    if not model:
        raise LlmNotConfigured(f"Aucun modèle configuré pour la tâche « {task} ».")
    return model


def _turn(db: Session) -> threading.RLock:
    """The questions asked together share one session: each uses it in its turn."""
    turn: threading.RLock = db.info.setdefault("ai_turn", threading.RLock())
    return turn


def month_spend_eur(db: Session, org_id: uuid.UUID) -> float:
    start = datetime.now(UTC).replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    with _turn(db):
        total = db.scalar(
            select(func.coalesce(func.sum(AiCall.cost_eur), 0)).where(
                AiCall.org_id == org_id, AiCall.created_at >= start
            )
        )
    return float(total or 0)


def ensure_budget(db: Session, org_id: uuid.UUID) -> None:
    """Raise if the organization has used its monthly AI budget (all AI tasks included)."""
    if month_spend_eur(db, org_id) >= float(runtime.effective("ai_monthly_budget_eur_per_org")):
        raise LlmBudgetExceeded("Budget IA mensuel de l'organisation atteint.")


DEFAULT_ANSWER_TOKENS = 4000  # retry budget of a truncated call that had no explicit limit


def parse_json_object(text: str) -> dict[str, Any]:
    """Accept raw JSON or JSON wrapped in a Markdown code fence."""
    text = text.strip()
    fence = re.match(r"^```(?:json)?\s*\n(.*?)\n```$", text, re.DOTALL)
    if fence:
        text = fence.group(1)
    data = json.loads(text)
    if not isinstance(data, dict):
        raise TypeError("the answer must be a JSON object")
    return data


def _call_provider(
    model: str,
    messages: list[dict[str, Any]],
    max_tokens: int | None = None,
    *,
    timeout: float | None = None,
    retries: int = 2,
    effort: str | None = None,
) -> tuple[str, int, int, float]:
    import litellm  # imported lazily: heavy, and unnecessary when no model is configured
    from litellm.exceptions import BadRequestError

    if max_tokens:  # the caller sizes the answer; recent models also reason before it
        max_tokens += get_settings().llm_reasoning_tokens
    key = runtime.api_key()  # the administration's key, else the server's (lot 5)

    def ask(effort: str | None) -> Any:
        return litellm.completion(
            model=model,
            messages=messages,
            response_format={"type": "json_object"},
            temperature=0,
            timeout=timeout or (300 if max_tokens and max_tokens > 4000 else 90),
            num_retries=retries,
            **({"max_tokens": max_tokens} if max_tokens else {}),
            **({"api_key": key} if key else {}),
            **_beyond(model, effort),
        )

    try:
        resp = ask(effort)
    except BadRequestError:
        if not effort_choice(model, effort):
            raise
        resp = ask(None)  # a model that takes no effort: slower, never without an answer
    content = resp.choices[0].message.content or ""
    usage = getattr(resp, "usage", None)
    # US dollars, converted: the journal and the budget are in euros
    cost = provider_cost_usd(litellm, resp) * get_settings().usd_eur_rate
    t_in = int(getattr(usage, "prompt_tokens", 0) or 0)
    t_out = int(getattr(usage, "completion_tokens", 0) or 0)
    if getattr(resp.choices[0], "finish_reason", None) == "length":
        raise LlmTruncated(content, t_in, t_out, cost)
    return content, t_in, t_out, cost


def provider_cost_usd(litellm: Any, resp: Any) -> float:
    """What the call was billed, in US dollars.

    The provider's own figure first (OpenRouter returns it with every answer): LiteLLM's
    price list does not know every model and then says 0, which would hide the cost from
    the journal and the monthly budget. The price list is only the fallback.
    """
    reported = (getattr(resp, "_hidden_params", None) or {}).get("response_cost")
    if not reported:
        reported = getattr(getattr(resp, "usage", None), "cost", None)
    if reported:
        return float(reported)
    try:
        return float(litellm.completion_cost(completion_response=resp) or 0.0)
    except Exception:  # noqa: BLE001 - unknown price for this model: log 0 rather than fail
        return 0.0


def _beyond(model: str, effort: str | None) -> dict[str, Any]:
    """What OpenRouter takes besides the usual parameters: the providers, the effort."""
    extra = provider_routing(model).get("extra_body", {}) | effort_choice(model, effort)
    return {"extra_body": extra} if extra else {}


def _rules_kept(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The same, with a mark for the provider: it keeps the first message a few minutes, and does
    not read it again in full at the next call. The rules only: what a company says is in the
    messages after, never marked. LiteLLM drops the mark for the models that do not know it."""
    rules, *said = messages
    return [{**rules, "cache_control": {"type": "ephemeral"}}, *said]


def complete[T: BaseModel](
    db: Session,
    *,
    org_id: uuid.UUID | None,
    task: str,
    messages: list[dict[str, Any]],
    response_model: type[T],
    prompt_version: str | None = None,
    bid_id: uuid.UUID | None = None,
    max_tokens: int | None = None,
    effort: str | None = None,
    again: bool = False,
) -> LlmResult[T]:
    """``effort``: how much the model reasons first, when it can be told. ``again``: the same
    rules (the first message, nothing of the company in it) are sent again within minutes.
    ``org_id`` None: a question of the platform (a client's request); its caller sets the limit."""
    model = model_for(task)
    wanted: dict[str, Any] = {"effort": effort} if effort else {}
    if org_id is not None:
        ensure_budget(db, org_id)

    conversation = list(messages)
    in_tokens = out_tokens = 0
    cost = 0.0
    last_error = ""
    for attempt in range(2):  # one call + one corrective retry
        began = time.monotonic()
        try:
            sent = _rules_kept(conversation) if again else conversation
            content, t_in, t_out, c = _call_provider(model, sent, max_tokens, **wanted)
        except LlmTruncated as cut:  # asking to fix the JSON would be cut the same way
            in_tokens, out_tokens, cost = in_tokens + cut.t_in, out_tokens + cut.t_out, cost + cut.c
            last_error = "réponse tronquée : limite de longueur atteinte"
            journal(
                db,
                org_id,
                bid_id,
                task,
                model,
                prompt_version,
                cut.t_in,
                cut.t_out,
                cut.c,
                began,
                last_error,
            )
            max_tokens = 2 * (max_tokens or DEFAULT_ANSWER_TOKENS)
            continue
        except Exception as exc:
            journal(
                db, org_id, bid_id, task, model, prompt_version, 0, 0, 0.0, began, str(exc)[:500]
            )
            raise LlmProviderError("Le service d'IA est momentanément indisponible.") from exc
        in_tokens, out_tokens, cost = in_tokens + t_in, out_tokens + t_out, cost + c
        try:
            raw = parse_json_object(content)
            data = response_model.model_validate(raw)
        except (ValueError, TypeError, ValidationError) as exc:
            last_error = str(exc)[:500]
            journal(
                db, org_id, bid_id, task, model, prompt_version, t_in, t_out, c, began, last_error
            )
            conversation = [
                *conversation,
                {"role": "assistant", "content": content},
                {
                    "role": "user",
                    "content": "Ta réponse n'est pas conforme au format demandé "
                    f"({last_error}). Réponds uniquement avec le JSON corrigé.",
                },
            ]
            continue
        journal(db, org_id, bid_id, task, model, prompt_version, t_in, t_out, c, began, None)
        return LlmResult(data, raw, model, prompt_version, in_tokens, out_tokens, cost)
    raise LlmInvalidOutput("Le modèle n'a pas produit de réponse exploitable.")


TOGETHER = 3  # questions of one work sent at the same time


def together[R](asks: Sequence[Callable[[], R]]) -> list[R]:
    """Several ``complete`` of one work (a DCE read in parts), a few at the same time: their
    answers, in the order of the questions. When one fails, those not sent yet are not, and its
    error is raised. The caller does not touch its session meanwhile."""
    if len(asks) < 2:
        return [ask() for ask in asks]
    with ThreadPoolExecutor(TOGETHER) as pool:
        answers = [pool.submit(ask) for ask in asks]
        try:
            return [answer.result() for answer in answers]
        except BaseException:
            pool.shutdown(wait=False, cancel_futures=True)
            raise


def journal(
    db: Session,
    org_id: uuid.UUID | None,
    bid_id: uuid.UUID | None,
    task: str,
    model: str,
    prompt_version: str | None,
    t_in: int,
    t_out: int,
    cost: float,
    began: float,
    error: str | None,
) -> None:
    with _turn(db):
        db.add(
            AiCall(
                org_id=org_id,
                bid_id=bid_id,
                task=task,
                model=model,
                prompt_version=prompt_version,
                input_tokens=t_in,
                output_tokens=t_out,
                cost_eur=Decimal(str(round(cost, 5))),
                latency_ms=int((time.monotonic() - began) * 1000),
                success=error is None,
                error=error,
            )
        )
        db.commit()


# Lot 5: the trial of a model before the administration saves it (spec §3.3)
PROBE_TASK = "settings_check"
PROBE_TIMEOUT_SECONDS = 60  # a provider that hangs must not keep the operator waiting
PROBE_MESSAGES = [
    {"role": "system", "content": 'Réponds uniquement par l\'objet JSON {"ok": true}.'},
    {"role": "user", "content": "Essai"},
]


def probe(db: Session, model: str) -> None:
    """One tiny call through the same route as the real ones (key, providers that keep no
    data), journaled for the platform (no company, no budget). Raises ``LlmError`` with the
    reason when the model does not answer ``{"ok": true}``."""
    began = time.monotonic()
    t_in = t_out = 0
    cost = 0.0
    reason: str | None = None
    try:
        content, t_in, t_out, cost = _call_provider(
            model, PROBE_MESSAGES, 50, timeout=PROBE_TIMEOUT_SECONDS, retries=0
        )
        try:
            data = parse_json_object(content)
        except (ValueError, TypeError):
            reason = "réponse illisible"
        else:
            if data.get("ok") is not True:
                reason = "réponse inattendue"
    except LlmTruncated as cut:
        t_in, t_out, cost = cut.t_in, cut.t_out, cut.c
        reason = "réponse tronquée"
    except Exception as exc:  # noqa: BLE001 - the provider's reason is shown to the operator
        reason = (str(exc) or type(exc).__name__)[:200]
        key = runtime.api_key()
        if key:
            reason = reason.replace(key, "•••")  # never a key on the screen or in the journal
    journal(db, None, None, PROBE_TASK, model, None, t_in, t_out, cost, began, reason)
    if reason is not None:
        raise LlmError(reason)
