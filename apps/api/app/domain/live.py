"""The live conversation, without any provider (ADR-073): what was said since Pilao last spoke,
what is really new in it, when it is over."""

import hashlib
import hmac
import json
import re
import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

from app.domain.assistant import storable

LONGEST = 2000  # characters of a question, as in writing
# The same as the page's (lib/voice.ts): the conversation is over, nothing is asked
LAST_WORDS = frozenset(
    {
        "stop",
        "arrete",
        "arrete toi",
        "termine",
        "merci",
        "merci au revoir",
        "au revoir",
        "c est tout",
        "merci c est tout",
        "non c est tout",
        "non merci c est tout",
        "c est tout merci",
        "c est bon merci",
    }
)


@dataclass(frozen=True)
class Heard:
    text: str  # what the person said since Pilao last spoke, in one piece
    replies: int  # how many times Pilao had spoken before


def _content(message: object) -> tuple[str, str]:
    """Who, and the words: the dots that stand for a silence are no words."""
    if not isinstance(message, dict):
        return "", ""
    content = message.get("content")
    if isinstance(content, list):
        parts = [p.get("text") for p in content if isinstance(p, dict)]
        content = " ".join(p for p in parts if isinstance(p, str))
    text = " ".join(str(storable(content)).split()) if isinstance(content, str) else ""
    return str(message.get("role") or ""), text if re.search(r"\w", text) else ""


def heard(messages: Iterable[object]) -> Heard:
    said: list[str] = []
    replies = 0
    for role, text in map(_content, messages):
        if not text:
            continue
        if role == "assistant":
            replies += 1
            said = []
        elif role == "user":
            said.append(text)
    return Heard(" ".join(said)[:LONGEST].strip(), replies)


def news(before: Heard | None, now: Heard, answered: bool) -> str:
    """What to answer now. The same words again, with nothing said by Pilao in between, were
    answered already: an empty text, the same answer is given again. Words added to a question
    already answered: those words alone, or a draft would be made twice."""
    if before is None or not answered or before.replies != now.replies:
        return now.text
    if now.text == before.text:
        return ""
    if now.text.startswith(f"{before.text} "):
        return now.text[len(before.text) :].strip()
    return now.text


def goodbye(text: str) -> bool:
    plain = unicodedata.normalize("NFD", text)
    plain = "".join(c for c in plain if not unicodedata.combining(c)).lower()
    return " ".join(re.sub(r"[^a-z]+", " ", plain).split()) in LAST_WORDS


def trial_words(key: str, conversation: str) -> str:
    """The question of the administration's trial: only Pilao can ask it, and only for this
    conversation. It comes back with the conversation's number, which is what is checked."""
    proof = hmac.new(key.encode(), conversation.encode(), hashlib.sha256).hexdigest()[:24]
    return f"Essai {proof}"


def minutes_cost(seconds: float, usd_per_minute: float) -> float:
    return max(0.0, seconds) / 60 * usd_per_minute


def fingerprint(settings: Any) -> str:
    """Changes when a release of Pilao changes the settings of the agent: to be tried again."""
    return hashlib.sha256(json.dumps(settings, sort_keys=True).encode()).hexdigest()[:16]
