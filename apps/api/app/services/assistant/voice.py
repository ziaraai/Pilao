"""The voice of the assistant (ADR-071), as the pages use it: French errors, nothing kept."""

from sqlalchemy.orm import Session

from app.ai import llm, speech
from app.core.errors import ApiError
from app.db.models import Organization
from app.domain.speech import BadSound, sound_seconds

LONGEST = 60  # seconds of a question; the page stops the microphone then
_TAIL = 1  # what the microphone may add before it stops
NOT_HEARD = "Je n'ai rien entendu. Réessayez plus près du micro."


def _unavailable(exc: llm.LlmError) -> ApiError:
    return ApiError(503, "voice_unavailable", str(exc))


def heard(db: Session, org: Organization, sound: bytes) -> str:
    try:
        seconds = sound_seconds(sound, longest=LONGEST + _TAIL)
    except BadSound:
        raise ApiError(422, "bad_sound", NOT_HEARD) from None
    try:
        text = speech.listen(db, org.id, sound, seconds)
    except llm.LlmError as exc:
        raise _unavailable(exc) from exc
    if not text:
        raise ApiError(422, "nothing_heard", NOT_HEARD)
    return text


def read(db: Session, org: Organization, text: str) -> bytes:
    try:
        return speech.speak(db, org.id, text)
    except llm.LlmError as exc:
        raise _unavailable(exc) from exc
