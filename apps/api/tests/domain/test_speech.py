"""What is said and what is heard (ADR-071), without any AI."""

import io
import math
import struct
import wave
from decimal import Decimal

import pytest

from app.domain.assistant import number_said, unknown_figures
from app.domain.speech import BadSound, aloud, in_digits, same_words, sound_seconds


@pytest.mark.parametrize(
    ("said", "written"),
    [
        ("quinze euros", "15 euros"),
        ("dix-huit euros de l'heure", "18 euros de l'heure"),
        ("vingt et un euros", "21 euros"),
        ("soixante et onze", "71"),
        ("quatre-vingts euros", "80 euros"),
        ("quatre-vingt-dix-sept", "97"),
        ("cent vingt mètres", "120 mètres"),
        ("deux cents", "200"),
        ("mille deux cent cinquante euros", "1250 euros"),
        ("trois mille", "3000"),
        ("deux millions cinq cent mille", "2500000"),
        ("quinze virgule cinq euros", "15,5 euros"),
        ("douze virgule vingt-cinq", "12,25"),
        ("deux et demi", "2,5"),
        ("Dupont et fils, dix pour cent", "Dupont et fils, 10 pour cent"),
        ("cinq dix", "5 10"),  # two numbers said one after the other are not added
        ("le devis de Vingtième Rue", "le devis de Vingtième Rue"),
        ("rien à compter", "rien à compter"),
        ("une facture pour un client", "une facture pour un client"),  # nobody said « 1 »
        ("un virgule cinq", "1,5"),
        ("deux heures et demie", "2,5 heures"),
        ("une heure et demie", "1,5 heure"),
        ("cent vingt et un mille", "121000"),
    ],
)
def test_the_numbers_said_in_words(said: str, written: str) -> None:
    assert in_digits(said) == written


def test_a_price_said_in_words_is_the_persons() -> None:
    assert number_said(Decimal(18), ["un devis à dix-huit euros"])
    assert number_said(Decimal(1250), ["mille deux cent cinquante euros"])
    assert number_said(Decimal("12.5"), ["douze euros cinquante"])
    assert number_said(Decimal("12.5"), ["12 euros 50 le mètre"])
    assert not number_said(Decimal(1), ["fais une facture pour un client"])
    assert not number_said(Decimal(19), ["un devis à dix-huit euros"])


def test_an_answer_may_repeat_a_price_said_in_words() -> None:
    assert unknown_figures("Le devis est à 18 €.", ["dix-huit euros"]) == []
    assert unknown_figures("Une remise de 10 %.", ["dix pour cent"]) == []
    assert unknown_figures("Le devis est à 19 €.", ["dix-huit euros"]) == ["19 €"]


@pytest.mark.parametrize(
    ("text", "said"),
    [
        ("Voici le devis, 936,00 € HT.", "Voici le devis, 936 euros hors taxes."),
        ("4 800,50 € TTC", "4800,50 euros toutes taxes comprises"),
        ("Il reste 1 € à payer.", "Il reste 1 euro à payer."),
        ("120 m² à 2,50 €/m²", "120 mètres carrés à 2,50 euros par mètre carré"),
        ("Remise de 10 %", "Remise de 10 pour cent"),
        ("Le devis n° D-2026-0012", "Le devis numéro D 2026 12"),
        ("2,5 h par jour, à 14 h 30", "2,5 heures par jour, à 14 heures 30"),
        ("Vitres · Accueil\nRemise", "Vitres, Accueil. Remise"),
    ],
)
def test_an_answer_ready_to_be_read_aloud(text: str, said: str) -> None:
    assert aloud(text) == said


def test_a_long_answer_is_cut_at_a_sentence() -> None:
    text = "Une phrase de vingt-huit signes. " * 40
    said = aloud(text)
    assert len(said) <= 620
    assert said.endswith("signes. La suite est à l'écran.")
    assert aloud("mot " * 400).endswith("mot. La suite est à l'écran.")


def sound(seconds: float, rate: int = 16_000, channels: int = 1, width: int = 2) -> bytes:
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setnchannels(channels)
        w.setsampwidth(width)
        w.setframerate(rate)
        n = int(seconds * rate) * channels
        wavy = (int(8000 * math.sin(i / 8)) for i in range(n))
        w.writeframes(b"".join(struct.pack("<h", v) for v in wavy) if width == 2 else bytes(n))
    return out.getvalue()


def test_the_sound_is_checked_before_it_is_sent() -> None:
    assert sound_seconds(sound(1.5), longest=60) == pytest.approx(1.5)
    for wrong in (
        b"",
        b"RIFF",
        b"\x1aE\xdf\xa3 webm",
        sound(1)[:30],
        sound(1, rate=44_100),
        sound(1, channels=2),
        sound(1, width=1),
        sound(0.1),
        sound(3),
    ):
        with pytest.raises(BadSound):
            sound_seconds(wrong, longest=2)


def test_a_header_that_lies_about_the_length_is_refused() -> None:
    long = sound(1) + bytes(200_000)  # more sound than the header says
    with pytest.raises(BadSound):
        sound_seconds(long, longest=2)


def test_what_was_heard_is_what_was_said() -> None:
    said = "Bonjour, ici Pilao. Le devis de la résidence des Tilleuls est prêt."
    assert same_words(said, "Bonjour ici Pilao, le devis de la residence des Tilleuls est prêt")
    assert same_words(said, "Bonjour, ici Pilaou. Le devis de la résidence des Tilleuls est prêt.")
    assert not same_words(said, "Merci d'avoir regardé cette vidéo !")
    assert not same_words(said, "")
