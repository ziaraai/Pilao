"""Where ElevenLabs asks Pilao its questions during a live conversation (ADR-073).

The only caller is their server, with the key Pilao gave it: no cookie here. It speaks the
« Chat Completions » format, streamed: a line from time to time while Pilao works (their side
gives up on a silent line), « Je regarde. » when it takes more than a moment, then the answer
in one piece, once its figures are checked.
"""

import asyncio
import json
import logging
import threading
import time
from collections.abc import AsyncIterator, Callable
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Header
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict
from sqlalchemy.orm import Session

from app.ai.realtime import NUMBER_HEADER
from app.core.errors import ApiError
from app.core.ratelimit import SlidingWindowLimiter
from app.db.session import get_sessionmaker
from app.domain.live import TONGUES
from app.services.assistant import live
from app.services.assistant.asker import Next
from app.workers.queue import JobQueue, get_job_queue

logger = logging.getLogger("pilao.live")
router = APIRouter(prefix="/voice", tags=["voice"])
_limiter = SlidingWindowLimiter(max_calls=60, window_seconds=60)  # for one conversation
_strangers = SlidingWindowLimiter(max_calls=60, window_seconds=60)  # each re-reads the settings
PATIENCE = 2.5  # seconds without a word before « Je regarde. »
PULSE = 1.0  # seconds between two empty lines: a listener who left is noticed


def get_sessions() -> Callable[[], Session]:
    """Answers outlive their request's own session: they take theirs."""
    return get_sessionmaker()


class QuestionIn(BaseModel):
    """What Pilao reads of a « Chat Completions » request; the rest is not its concern."""

    model_config = ConfigDict(extra="ignore")

    messages: list[Any] = []
    tools: list[Any] | None = None


def _chunk(delta: dict[str, Any], end: str | None = None) -> str:
    body = {
        "id": "pilao",
        "object": "chat.completion.chunk",
        "created": int(time.time()),
        "model": "pilao",
        "choices": [{"index": 0, "delta": delta, "finish_reason": end}],
    }
    return f"data: {json.dumps(body, ensure_ascii=False)}\n\n"


def _tool(tools: list[Any] | None, name: str) -> dict[str, Any] | None:
    """The call of one of ElevenLabs' own tools (hang up, stay silent), if it was offered."""
    for offered in tools or []:
        about = offered.get("function") if isinstance(offered, dict) else None
        if not isinstance(about, dict) or about.get("name") != name:
            continue
        required = (about.get("parameters") or {}).get("required") or []
        return {
            "index": 0,
            "id": f"pilao-{name}",
            "type": "function",
            "function": {"name": name, "arguments": json.dumps(dict.fromkeys(required, "ok"))},
        }
    return None


async def _spoken(
    work: Callable[[Callable[[Next], None]], live.Reply], tools: list[Any] | None, looking: str
) -> AsyncIterator[str]:
    loop = asyncio.get_running_loop()
    steps: asyncio.Queue[Next | live.Reply] = asyncio.Queue()
    gone = threading.Event()

    def told(step: Next) -> None:
        if gone.is_set():
            raise live.Interrupted
        loop.call_soon_threadsafe(steps.put_nowait, step)

    def run() -> None:
        try:
            out = work(told)
        except live.Interrupted:
            out = live.SILENCE
        except Exception:
            logger.exception("a live question was not answered")
            out = live.Reply(live.UNAVAILABLE)
        if not gone.is_set():
            loop.call_soon_threadsafe(steps.put_nowait, out)

    threading.Thread(target=run, name="live-answer", daemon=True).start()
    began, waited = time.monotonic(), False
    out: live.Reply | None = None
    try:
        yield _chunk({"role": "assistant", "content": ""})
        while out is None:
            step: Next | live.Reply | None = None
            try:
                step = await asyncio.wait_for(steps.get(), PULSE)
            except TimeoutError:
                yield ": \n\n"
            if isinstance(step, live.Reply):
                out = step
            elif not waited and (step == "tool" or time.monotonic() - began > PATIENCE):
                waited = True
                yield _chunk({"content": looking})
        if out.text:
            yield _chunk({"content": out.text})
        wanted = "end_call" if out.then == "end" else None if out.text else "skip_turn"
        call = _tool(tools, wanted) if wanted else None
        if call is not None:
            yield _chunk({"tool_calls": [call]})
        yield _chunk({}, "tool_calls" if call is not None else "stop")
        yield "data: [DONE]\n\n"
    finally:
        gone.set()


@router.post("/chat/completions")
def answer(
    body: QuestionIn,
    sessions: Annotated[Callable[[], Session], Depends(get_sessions)],
    queue: Annotated[JobQueue, Depends(get_job_queue)],
    authorization: Annotated[str | None, Header()] = None,
    number: Annotated[str, Header(alias=NUMBER_HEADER, max_length=200)] = "",
) -> StreamingResponse:
    if not live.known(authorization):
        _strangers.check("")
        if not live.known(authorization, fresh=True):
            raise ApiError(401, "not_authenticated", "Clé inconnue.")
    _limiter.check(number)

    def work(told: Callable[[Next], None]) -> live.Reply:
        return live.reply(sessions, queue, number, body.messages, told)

    return StreamingResponse(
        _spoken(work, body.tools, TONGUES[live.tongue()].looking),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},  # nginx: line by line
    )
