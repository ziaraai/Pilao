"""« Le point du jour » (ADR-086): what matters this morning, in a few lines, most pressing
first. Pure rules, no AI: ``services/assistant/brief.py`` gathers the facts."""

from collections.abc import Iterable
from dataclasses import dataclass, replace

SHOWN = 5

# Lines of the CRM's « À traiter » said together when there are several, and where to see them
_SEVERAL = {
    "invoice_late": ("factures à relancer", "/crm/factures?filtre=en-retard"),
    "quote_question": ("devis avec une question du client", "/crm/devis"),
    "quote_accepted": ("devis signés par les clients", "/crm/devis?filtre=acceptes"),
    "quote_refused": ("devis refusés par les clients", "/crm/devis?filtre=perdus"),
    "quote_follow_up": ("devis sans réponse à relancer", "/crm/devis"),
    "quote_expiring": ("devis bientôt expirés", "/crm/devis"),
    "visit_without_agent": ("passages sans agent cette semaine", "/crm/planning"),
    "visit_not_clocked": ("passages à pointer", "/crm/planning"),
    "contract_notice": ("contrats à revoir avant leur échéance", "/crm/contrats"),
    "invoice_ready": ("factures prêtes à envoyer", "/crm/factures?filtre=brouillons"),
    "project_to_invoice": ("chantiers à facturer", "/crm/chantiers?filtre=termines"),
    "order_late": ("commandes en retard", "/crm/commandes"),
    "won_without_contract": ("marchés gagnés sans contrat", "/crm/contrats"),
    "missing_without_visit": ("produits qui manquent chez des clients", "/crm"),
}
# the order, whatever each part gives: first what is lost if it waits
_ORDER = (
    "reminder",
    "urgent",
    "visits",
    "visit_without_agent",
    "quote_question",
    "invoice_late",
    "soon",
    "notices",
)
# one record that waits: what to do of it is not always in its title
_ALONE = {
    "invoice_late": "À relancer",
    "invoice_ready": "À envoyer",
    "quote_question": "Le client demande",
    "quote_follow_up": "À relancer",
    "project_to_invoice": "À facturer",
}


@dataclass(frozen=True)
class Line:
    kind: str
    title: str
    detail: str
    href: str | None
    id: str = ""


def _rank(line: Line) -> int:
    return _ORDER.index(line.kind) if line.kind in _ORDER else len(_ORDER)


def grouped(lines: Iterable[Line]) -> list[Line]:
    """« 3 factures à relancer » rather than three lines."""
    by_kind: dict[str, list[Line]] = {}
    for line in lines:
        by_kind.setdefault(line.kind, []).append(line)
    out = []
    for kind, same in by_kind.items():
        if kind not in _SEVERAL:
            out += same
        elif len(same) == 1:
            alone, only = _ALONE.get(kind), same[0]
            detail = f"{alone} : {only.detail[:1].lower()}{only.detail[1:]}" if alone else ""
            out.append(replace(only, detail=detail or only.detail))
        else:
            words, href = _SEVERAL[kind]
            named = " ; ".join(line.title for line in same[:2])
            more = f" ; et {len(same) - 2} de plus" if len(same) > 2 else ""
            out.append(Line(kind, f"{len(same)} {words}", named + more, href))
    return out


def shortened(lines: Iterable[Line]) -> tuple[list[Line], int]:
    """The lines to show, and how many were left out. The person's own reminders always show."""
    ordered = sorted(grouped(lines), key=_rank)  # stable: each part is in its own order
    own = sum(line.kind == "reminder" for line in ordered)
    most = max(SHOWN, own)
    return ordered[:most], max(len(ordered) - most, 0)
