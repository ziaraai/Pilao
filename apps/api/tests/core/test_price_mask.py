"""The mask of the amounts (ADR-066): what leaves the API for an account without the prices."""

from app.core.price_mask import mask


def test_every_amount_and_rate_leaves_empty_at_any_depth() -> None:
    out = mask(
        {
            "title": "Entretien",
            "annual_price_cents": 120_000,
            "vat_bp": 2000,
            "items": [{"cost_cents": 1, "quantity": "2"}, [{"margin_bp": 12}]],
        }
    )
    assert out == {
        "title": "Entretien",
        "annual_price_cents": None,
        "vat_bp": None,
        "items": [{"cost_cents": None, "quantity": "2"}, [{"margin_bp": None}]],
    }


def test_the_amounts_a_buyer_published_and_the_range_of_the_watch_stay() -> None:
    shown = {"estimated_amount_cents": 5, "min_amount_cents": 2, "max_amount_cents": 3}
    assert mask(shown) == shown


def test_the_turnover_and_the_amount_of_a_reference_leave_empty() -> None:
    """The company's own figures (ADR-099)."""
    own = {"revenue_y1_cents": 1, "activity_y1_cents": 1, "amount_cents": 4}
    assert mask(own) == dict.fromkeys(own)
