"""What almost every tender asks (US-1.8, ADR-099): the usual promises of a company, and the
8 pieces of information shown first in its profile. Pure rules."""

import re
from dataclasses import dataclass

from app.domain.memoir_checks import marker_key


@dataclass(frozen=True)
class Usual:
    label: str
    example: str
    about: str  # how a sentence speaks of it (app.domain.promises)
    also: str = ""  # the other words people use for it, beside those of its label


# The promises most buyers ask; the value is always the company's own.
USUAL_COMMITMENTS: dict[str, Usual] = {
    "rework": Usual(
        "Délai de reprise d'une prestation mal faite",
        "24 heures",
        r"\b(repris|repren|refai|refon|corrig)",
        "travail defaut conforme",
    ),
    "replacement": Usual(
        "Délai de remplacement d'un agent absent",
        "4 heures",
        r"\bremplac",
        "personne salarie absence",
    ),
    "reinforcement": Usual("Délai pour envoyer du renfort", "48 heures", r"\brenfort"),
    "waste": Usual(
        "Déchets triés ou valorisés",
        "80 % des déchets",
        r"\bdechet",
        "valorisation recyclage recycles",
    ),
    "noise": Usual("Niveau de bruit à ne pas dépasser", "70 dB(A)", r"\b(bruit|sonore|db)\b"),
}


def usual_commitment(said: str) -> str | None:
    """« délai de reprise »: a usual promise. Every word counts: « reprise du personnel » is
    another promise, which the company writes itself."""
    words = [w for w in marker_key(said).split() if len(w) > 3 and w != "delai"]
    for key, usual in USUAL_COMMITMENTS.items():
        own = {w[:4] for w in marker_key(f"{usual.label} {usual.also}").split()}
        known = all(w[:4] in own or re.search(usual.about, w) for w in words)
        if known and re.search(usual.about, " ".join(words)):
            return key
    return None


@dataclass(frozen=True)
class Held:
    """What the profile and the vault hold."""

    site_managers: int
    deputies: int
    staff: int
    references: int
    references_with_contact: int
    insurance: bool
    revenue_years: int
    machines: int
    machines_known: int  # with a brand or a model, and a noise level
    products: int
    products_with_sheet: int
    commitments: frozenset[str]


@dataclass(frozen=True)
class Essential:
    key: str
    label: str
    done: bool
    detail: str | None  # what is left, once it is started
    where: str  # the part of the profile, or « vault »


def essentials(held: Held) -> list[Essential]:
    lead = held.site_managers + held.deputies
    promised = {"rework", "replacement"} <= held.commitments
    return [
        Essential(
            "people",
            "Responsable de chantier et suppléant",
            bool(held.site_managers and held.deputies),
            (
                None
                if not lead
                else "Le suppléant manque." if held.site_managers else "Le responsable manque."
            ),
            "moyens",
        ),
        Essential("staff", "Nombre de personnes par métier", held.staff > 0, None, "moyens"),
        Essential(
            "references",
            "Trois chantiers semblables, avec un contact",
            held.references_with_contact >= 3,
            (f"{held.references_with_contact} sur 3 avec un contact." if held.references else None),
            "references",
        ),
        Essential("insurance", "Assurance responsabilité civile", held.insurance, None, "vault"),
        Essential(
            "revenue",
            "Chiffre d'affaires des trois dernières années",
            held.revenue_years >= 3,
            f"{held.revenue_years} sur 3." if held.revenue_years else None,
            "chiffre-affaires",
        ),
        Essential(
            "equipment",
            "Machines : marque, modèle, bruit",
            held.machines_known > 0,
            "La marque ou le bruit manque." if held.machines else None,
            "moyens",
        ),
        Essential(
            "products",
            "Produits et fiches de sécurité",
            held.products_with_sheet > 0,
            "Les fiches de sécurité manquent." if held.products else None,
            "moyens",
        ),
        Essential(
            "commitments",
            "Délais de reprise et de remplacement",
            promised,
            "Un des deux délais manque." if held.commitments & {"rework", "replacement"} else None,
            "engagements",
        ),
    ]
