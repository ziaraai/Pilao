"""The mask of the amounts (ADR-066): what leaves the API for an account without the prices."""

from app.core.price_mask import mask


def test_every_amount_and_rate_leaves_empty_at_any_depth() -> None:
    out = mask(
        {
            "title": "Entretien",
            "annual_price_cents": 120_000,
            "vat_bp": 2000,
            "items": [{"cost_cents": 1, "quantity": "2"}, [{"margin_bp": 12}]],
        },
        "/crm/contracts",
    )
    assert out == {
        "title": "Entretien",
        "annual_price_cents": None,
        "vat_bp": None,
        "items": [{"cost_cents": None, "quantity": "2"}, [{"margin_bp": None}]],
    }


def test_the_amounts_a_buyer_published_or_the_company_declares_stay() -> None:
    notice = {"estimated_amount_cents": 5_000_000}
    assert mask(notice, "/tenders") == notice and mask(notice, "/dashboard") == notice
    declared = {"revenue_y1_cents": 1, "min_amount_cents": 2, "max_amount_cents": 3}
    assert mask(declared, "/profile") == declared
    reference = {"amount_cents": 4}
    assert mask(reference, "/profile/references") == reference
    assert mask(reference, "/profile/references/12") == reference
    assert mask(reference, "/bids/12/memoir") == reference
    assert mask(reference, "/crm/invoices") == {"amount_cents": None}
