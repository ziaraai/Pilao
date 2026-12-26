"""What a client may do with the quote opened from its link (ADR-093)."""

from datetime import date

import pytest

from app.domain.quote_acceptance import device_of, link_state, signature_problem, with_link

TODAY = date(2026, 12, 26)
FINE = {
    "answer": None,
    "same_version": True,
    "stage": "sent",
    "until": date(2027, 1, 25),
    "today": TODAY,
}


@pytest.mark.parametrize(
    ("change", "state"),
    [
        ({}, "open"),
        ({"stage": "accepted"}, "open"),  # said by phone: the signature still helps
        ({"until": TODAY}, "open"),  # its last day
        ({"until": None}, "open"),
        ({"until": date(2026, 12, 25)}, "expired"),
        ({"same_version": False}, "changed"),
        ({"same_version": False, "until": date(2026, 12, 25)}, "changed"),
        ({"stage": "draft"}, "changed"),  # taken back
        ({"stage": "lost"}, "changed"),
        # what was answered stays, whatever the quote became
        ({"answer": "accepted", "same_version": False, "stage": "draft"}, "accepted"),
        ({"answer": "refused", "stage": "lost"}, "refused"),
    ],
)
def test_the_state_of_a_link(change: dict[str, object], state: str) -> None:
    assert link_state(**{**FINE, **change}) == state  # type: ignore[arg-type]


def test_a_signature_is_more_than_a_dot() -> None:
    assert signature_problem([]) is not None
    assert signature_problem([[(0.5, 0.5)]]) is not None  # a dot
    assert signature_problem([[(0.5, 0.5), (0.52, 0.5)]]) is not None  # a slip of the finger
    assert signature_problem([[(0.1, 0.5), (0.4, 0.2), (0.7, 0.8)]]) is None
    # several short strokes make one
    assert signature_problem([[(0.1, 0.5), (0.2, 0.5)], [(0.3, 0.5), (0.4, 0.6)]]) is None


def test_the_place_of_the_link_in_the_message() -> None:
    url = "https://app.pilao.pro/d/abc"
    message = "Bonjour,\n\nÀ lire ici :\n[lien du devis]\n\nCordialement"
    assert with_link(message, url) == f"Bonjour,\n\nÀ lire ici :\n{url}\n\nCordialement"
    assert with_link("ici : [ Lien du devis ]", url) == f"ici : {url}"  # as a person retypes it
    assert with_link("Bonjour,\nsans lien", url) is None  # taken off on purpose


def test_the_device_is_said_in_two_words() -> None:
    iphone = (
        "Mozilla/5.0 (iPhone; CPU iPhone OS 19_1 like Mac OS X) AppleWebKit/605.1.15 "
        "(KHTML, like Gecko) Version/19.1 Mobile/15E148 Safari/604.1"
    )
    pixel = "Mozilla/5.0 (Linux; Android 16) AppleWebKit/537.36 Chrome/143.0 Mobile Safari/537.36"
    assert device_of(iphone) == "Safari, iPhone"
    assert device_of(pixel) == "Chrome, Android"
    assert device_of("curl/8") is None and device_of(None) is None
