"""« Le point du jour » (ADR-086): what comes first, what is said together."""

from app.domain.brief import Line, shortened


def line(kind: str, title: str = "x", detail: str = "Détail") -> Line:
    return Line(kind, title, detail, f"/{kind}")


def test_what_cannot_wait_comes_first() -> None:
    kinds = ["stock_to_order", "notices", "soon", "invoice_late", "visits", "urgent", "reminder"]
    lines, more = shortened(line(k) for k in kinds)
    assert [x.kind for x in lines] == ["reminder", "urgent", "visits", "invoice_late", "soon"]
    assert more == 2


def test_several_of_a_kind_make_one_line() -> None:
    late = [line("invoice_late", f"Facture F-{n}") for n in range(1, 4)]
    [one], more = shortened(late)
    assert (one.title, one.href) == ("3 factures à relancer", "/crm/factures?filtre=en-retard")

    assert one.detail == "Facture F-1 ; Facture F-2 ; et 1 de plus"
    assert more == 0


def test_one_alone_says_what_to_do() -> None:
    [one], _ = shortened([line("invoice_late", "Facture F-1", "Échue le 02/12")])
    assert (one.title, one.detail) == ("Facture F-1", "À relancer : échue le 02/12")
    assert one.href == "/invoice_late"


def test_every_reminder_shows() -> None:
    lines, more = shortened([*(line("reminder", str(n)) for n in range(7)), line("urgent")])
    assert len(lines) == 7 and more == 1
    assert shortened([]) == ([], 0)


def test_several_lines_open_the_tab_where_they_are() -> None:
    kinds = {
        "quote_accepted": "/crm/devis?filtre=acceptes",
        "quote_refused": "/crm/devis?filtre=perdus",
        "quote_follow_up": "/crm/devis",  # « En cours », where the list opens
        "invoice_ready": "/crm/factures?filtre=brouillons",
        "project_to_invoice": "/crm/chantiers?filtre=termines",
    }
    for kind, href in kinds.items():
        [several], _ = shortened([line(kind), line(kind)])
        assert several.href == href, kind
