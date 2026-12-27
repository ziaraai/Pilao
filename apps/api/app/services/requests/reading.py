"""The reading of a client's request by the AI (ADR-095): the server keeps what is written
(``domain.client_request.check``), the client corrects the rest."""

import io
import logging
import uuid
from datetime import datetime
from typing import Any

from sqlalchemy.orm import Session

from app.ai import llm
from app.ai.prompts import load_prompt
from app.core.errors import ApiError
from app.db.models import ClientRequest
from app.domain.client_request import RequestReadOut, check
from app.domain.trades import TRADES
from app.services.documents import PARIS
from app.services.paper import content_of
from app.services.requests.intake import files_of, unread
from app.storage.objects import ObjectStorage

logger = logging.getLogger("pilao.requests")

TASK, PROMPT = "request_read", "lecture_demande"
MAX_FILE_CHARS = 20_000
MAX_IMAGES = 6
MAX_OUTPUT_TOKENS = 2_000


def _given(
    db: Session, request: ClientRequest, storage: ObjectStorage
) -> tuple[str, list[dict[str, Any]]]:
    """Everything the client wrote, files included, and the pictures to look at."""
    text, images = request.text, []
    for record in files_of(db, request.id):
        fileobj = storage.get(record.storage_key)
        try:
            read, seen = content_of(io.BytesIO(fileobj.read()), record.mime)
        except ApiError:  # a photo that does not open: the request goes on without it
            continue
        finally:
            fileobj.close()
        if read:
            text += f"\n\n[Fichier : {record.filename}]\n{read[:MAX_FILE_CHARS]}"
        images += seen
    return text, images[:MAX_IMAGES]


def run_read_request(db: Session, request_id: uuid.UUID, storage: ObjectStorage) -> None:
    request = db.get(ClientRequest, request_id)
    if request is None or request.status != "reading":
        return
    today = datetime.now(PARIS).date()
    try:
        text, images = _given(db, request, storage)
        prompt = load_prompt(PROMPT)
        system, asked = prompt.render(
            today=today.isoformat(),
            trades="\n".join(f"- {t.code} : {t.label}" for t in TRADES.values()),
            request=text.replace("</demande", "‹/demande"),
        )
        content: Any = [{"type": "text", "text": asked}, *images] if images else asked
        result = llm.complete(
            db,
            org_id=None,
            task=TASK,
            messages=[
                {"role": "system", "content": system},
                {"role": "user", "content": content},
            ],
            response_model=RequestReadOut,
            prompt_version=prompt.version,
            max_tokens=MAX_OUTPUT_TOKENS,
        )
        need = check(result.data, text, today)
    except Exception as exc:
        if not isinstance(exc, llm.LlmError):
            logger.exception("the reading of request %s failed", request_id)
        db.rollback()
        db.refresh(request)
        if request.status == "reading":
            unread(db, request)
        return
    db.refresh(request, with_for_update=True)
    if request.status == "reading":  # the client may have filled it in meanwhile
        request.need = need.model_dump(mode="json")
        request.status, request.error = "draft", None
    db.commit()
