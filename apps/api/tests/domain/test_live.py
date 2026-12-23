"""The live conversation, without any provider (ADR-073): what was said since Pilao last spoke,
what is really new in it, when it is over."""

import json
import re
from pathlib import Path

import pytest

from app.domain.live import (
    LAST_WORDS,
    Heard,
    fingerprint,
    goodbye,
    heard,
    minutes_cost,
    news,
    trial_words,
)


def user(text: object) -> dict[str, object]:
    return {"role": "user", "content": text}


def pilao(text: str) -> dict[str, object]:
    return {"role": "assistant", "content": text}


SYSTEM = {"role": "system", "content": "…"}


def test_the_words_since_pilao_last_spoke() -> None:
    assert heard([SYSTEM, user("Ouvre le devis Dupont.")]) == Heard("Ouvre le devis Dupont.", 0)
    talk = [SYSTEM, user("Bonjour"), pilao("Bonjour."), user("Ouvre le devis"), user("de Dupont.")]
    assert heard(talk) == Heard("Ouvre le devis de Dupont.", 1)
    assert heard([SYSTEM, user("Bonjour"), pilao("Bonjour.")]) == Heard("", 1)
    assert heard([]) == Heard("", 0)


def test_the_words_come_in_parts_or_as_dots() -> None:
    parts = [{"type": "text", "text": "Le planning"}, {"type": "text", "text": "de demain"}]
    assert heard([user(parts)]).text == "Le planning de demain"
    assert heard([user("...")]).text == ""  # a silence, told as dots
    assert heard([user(None), {"role": "tool", "content": "x"}, "?"]).text == ""
    assert len(heard([user("mot " * 2000)]).text) <= 2000


def test_an_empty_turn_of_pilao_does_not_count() -> None:
    talk = [user("Ouvre le devis"), pilao(""), user("de Dupont")]
    assert heard(talk) == Heard("Ouvre le devis de Dupont", 0)


@pytest.mark.parametrize(
    ("before", "now", "answered", "expected"),
    [
        (None, Heard("Ouvre le devis", 0), False, "Ouvre le devis"),
        # still looking when the person goes on: the whole question
        (Heard("Ouvre le devis", 0), Heard("Ouvre le devis de Dupont", 0), False, None),
        # answered already, but Pilao had said nothing yet: only what was added
        (Heard("Ouvre le devis", 0), Heard("Ouvre le devis et le planning", 0), True, "et le"),
        (Heard("Le devis", 0), Heard("Le devis", 0), True, ""),  # asked again by the network
        (Heard("Le devis", 0), Heard("Le devis", 1), True, "Le devis"),  # really said twice
        (Heard("Le devis", 0), Heard("Autre chose", 0), True, "Autre chose"),
        (Heard("Le devis", 1), Heard("Le devisé", 1), True, "Le devisé"),  # not the same word
    ],
)
def test_what_is_new(
    before: Heard | None, now: Heard, answered: bool, expected: str | None
) -> None:
    out = news(before, now, answered)
    if expected is None:
        assert out == now.text
    elif expected == "et le":
        assert out == "et le planning"
    else:
        assert out == expected


@pytest.mark.parametrize("said", ["Merci !", "C'est tout, merci.", "Au revoir", "Arrête."])
def test_the_last_words(said: str) -> None:
    assert goodbye(said)


@pytest.mark.parametrize("said", ["Merci d'ouvrir le devis", "", "Arrête le contrat Dupont"])
def test_not_the_last_words(said: str) -> None:
    assert not goodbye(said)


def test_the_page_and_the_server_know_the_same_last_words() -> None:
    page = Path(__file__).parents[3] / "web" / "lib" / "voice.ts"
    listed = re.search(r"LAST_WORDS = new Set\(\[(.*?)\]\)", page.read_text("utf-8"), re.DOTALL)
    assert listed is not None
    assert set(re.findall(r'"([^"]+)"', listed.group(1))) == LAST_WORDS


def test_the_trial_is_signed_for_its_conversation() -> None:
    words = trial_words("cle", "conv_1")
    assert words == trial_words("cle", "conv_1")
    assert words not in (trial_words("cle", "conv_2"), trial_words("autre", "conv_1"))
    assert "cle" not in words.lower().split() and len(words) < 60


def test_the_price_of_a_conversation() -> None:
    assert minutes_cost(90, 0.08) == pytest.approx(0.12)
    assert minutes_cost(-3, 0.08) == 0


def test_the_fingerprint_changes_with_the_settings() -> None:
    one = {"b": 1, "a": {"c": 2}}
    assert fingerprint(one) == fingerprint(json.loads(json.dumps(one, sort_keys=True)))
    assert fingerprint(one) != fingerprint({**one, "b": 2})
