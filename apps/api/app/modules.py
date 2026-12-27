"""The modules of Pilao (lot 3, ADR-041): blocks of the product a company has or not.

A module is declared here once: its key, its name and what it contains. A company's active
modules are ``organizations.modules``; the routes of a module are guarded by
``core.deps.require_module`` and its background work skips the companies without it. Adding a
module later (a CRM, stock) means writing its code and adding one entry to ``MODULES``.
"""

from collections.abc import Iterable
from dataclasses import dataclass

from app.core import runtime
from app.core.errors import ApiError
from app.db.models import Organization


@dataclass(frozen=True)
class PaidAction:
    """An action that costs credits (lot 4). Its price is set in the administration; this is
    the starting one. ``ai_task``: the ``ai_calls.task`` of its AI calls (its real cost)."""

    key: str
    name: str
    default_credits: int
    ai_task: str


@dataclass(frozen=True)
class Module:
    key: str
    name: str
    description: str
    contents: tuple[str, ...]  # what it brings, shown in the administration
    nav: tuple[str, ...]  # its entries in the company's menu
    actions: tuple[PaidAction, ...] = ()  # what it charges credits for (lot 4)


MODULES: tuple[Module, ...] = (
    Module(
        key="veille",
        name="Veille des annonces",
        description="Les annonces publiques qui correspondent à l'entreprise, chaque matin.",
        contents=(
            "les annonces BOAMP et TED filtrées pour l'entreprise et notées par l'IA",
            "les alertes du matin",
        ),
        nav=("Annonces",),
    ),
    Module(
        key="reponse",
        name="Réponse aux appels d'offres",
        description="Du DCE déposé au dossier prêt à relire : analyse, mémoire, documents.",
        contents=(
            "les dossiers",
            "le dépôt et l'analyse du DCE",
            "le mémoire technique",
            "le DC1/DC2 et les exports",
            "le coffre-fort et ses rappels",
            "la base documentaire",
        ),
        nav=("Dossiers", "Coffre-fort", "Base documentaire"),
        actions=(
            PaidAction("dce_analysis", "Analyse du DCE", 2, "dce_extraction"),
            PaidAction("memoir_generation", "Rédaction du mémoire", 5, "memoir_generation"),
            PaidAction("chapter_regeneration", "Régénérer un chapitre", 1, "memoir_regeneration"),
            PaidAction(
                "profile_prefill",
                "Pré-remplir le profil depuis vos documents",
                1,
                "profile_extraction",
            ),
            # « Remplir sans taper » (ADR-101): a plate, a safety sheet, a CV
            PaidAction("profile_read", "Lire une plaque, une fiche ou un CV", 0, "profile_read"),
            # A comment on the analysis (ADR-068): one point read again in the DCE
            PaidAction("point_review", "Relire un point de l'analyse", 1, "point_review"),
            # « Ce qu'il manque » (ADR-048): one sentence completed with the profile's data
            PaidAction("marker_fill", "Compléter une information", 0, "marker_fill"),
            # A comment on the memoir (ADR-078): one passage changed as the company says
            PaidAction("passage_change", "Corriger un passage du mémoire", 0, "passage_change"),
            # Chiffrage (ADR-049): the AI finds the cells to price in the buyer's file
            PaidAction("price_read", "Lire un fichier de prix", 1, "price_read"),
            # Estimated hours (ADR-062): the surfaces and frequencies written in the DCE
            PaidAction("surface_read", "Lire les surfaces", 1, "surface_read"),
            # Consultations (ADR-052): « Prestations comprises » read in the CCTP
            PaidAction("quote_draft", "Préparer un devis", 1, "quote_draft"),
        ),
    ),
    # Module CRM, lot 1 (ADR-058): sold apart, never given by default
    Module(
        key="crm",
        name="CRM",
        description=(
            "Clients, devis, contrats, planning, chantiers, stock et factures : la gestion de tous"
            " les jours."
        ),
        contents=(
            "les clients, leurs contacts et leurs adresses d'intervention",
            "les devis, leur suivi et leur marge",
            "les contrats d'entretien et leurs échéances",
            "l'équipe, le planning des passages et les chantiers",
            "le pointage des heures depuis le téléphone des agents",
            "le tableau de bord du CRM",
            "les factures (Factur-X), les paiements et les relances",
            "les statistiques et les heures pour la paie",
            "le stock du dépôt, les commandes aux fournisseurs et les listes à emporter",
        ),
        nav=(
            "Tableau de bord",
            "Planning",
            "Clients",
            "Devis",
            "Contrats",
            "Chantiers",
            "À emporter",
            "Stock",
            "Commandes",
            "Factures",
            "Statistiques",
            "Équipe",
        ),
        actions=(
            # « Importer un devis » (ADR-080): a quote made before, read by the AI
            PaidAction("quote_import", "Lire un devis importé", 1, "quote_import"),
        ),
    ),
    # ADR-095: never given by default; its quotes are the CRM's
    Module(
        key="demandes",
        name="Demandes de clients",
        description="Des clients écrivent leur besoin à Pilao ; l'entreprise reçoit celles de son"
        " métier, près de chez elle. Il faut aussi le CRM.",
        contents=(
            "les demandes de son métier, à la distance qu'elle choisit",
            "le devis préparé avec ses prix, ses cadences et ses anciens devis",
            "rien ne part sans elle ; trois jours pour répondre",
        ),
        nav=("Demandes",),
    ),
    # ADR-069: never given by default; it works on what the other modules hold
    Module(
        key="assistant",
        name="Assistant",
        description="Demander à Pilao, qui répond, ouvre le bon écran ou fait le travail demandé.",
        contents=(
            "retrouver un devis, une facture, un chantier, un client par son nom",
            "le planning, les heures, le stock, les chiffres, selon les droits du compte",
            "faire ce qu'on lui demande ; ce qui part ou s'efface attend un « oui »",
            "un ancien devis donné en fichier ou en photo : lu, enregistré, envoyé",
        ),
        nav=(),
    ),
)
# what a new company has when nothing says otherwise: the appels d'offres, not the CRM
DEFAULT_MODULES: tuple[str, ...] = ("veille", "reponse")
BY_KEY: dict[str, Module] = {m.key: m for m in MODULES}
PAID_ACTIONS: tuple[PaidAction, ...] = tuple(a for m in MODULES for a in m.actions)
ACTION_BY_KEY: dict[str, PaidAction] = {a.key: a for a in PAID_ACTIONS}
MODULE_OF_ACTION: dict[str, str] = {a.key: m.key for m in MODULES for a in m.actions}


def active_modules(org: Organization) -> list[str]:
    """The company's modules known to this code, in the registry's order."""
    present = set(org.modules or ())
    return [m.key for m in MODULES if m.key in present]


def has_module(org: Organization, key: str) -> bool:
    return key in active_modules(org)


def has_paid_actions(modules: Iterable[str] | None) -> bool:
    """Lot 4: whether one of a company's modules (``org.modules``) has a paid action. Without
    any, its credits mean nothing to it: no balance shown, no « plus de crédits » alert."""
    present = set(modules or ())
    return any(m.actions for m in MODULES if m.key in present)


def module_disabled_error() -> ApiError:
    support = str(runtime.effective("support_email") or "").strip()
    contact = f"Contactez Pilao : {support}." if support else "Contactez Pilao."
    return ApiError(
        403,
        "module_disabled",
        f"Ce module n'est pas activé pour votre entreprise. {contact}",
    )
