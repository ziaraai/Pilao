"""What each tool takes. A model gives « » or null for what it was not told: both are None."""

from datetime import date
from decimal import Decimal
from typing import Annotated, Any, Literal, get_args, get_origin

from pydantic import (
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    StringConstraints,
    field_validator,
)

from app.domain.analysis_points import POINTS
from app.schemas.crm_search import SearchKind

Words = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
ListKind = Literal["quote", "invoice", "contract", "project", "order", "client", "bid"]
Day = Annotated[date, Field(description="AAAA-MM-JJ")]
WHAT = "Les mots de l'utilisateur (« Dupont »), un numéro, ou la référence courte r-… d'une fiche."


def _yes(value: object) -> object:
    """A yes as a model writes it; nothing said is a no."""
    if isinstance(value, str):
        return value.strip().lower() in ("true", "oui", "vrai", "yes", "1")
    return bool(value)


Yes = Annotated[bool, BeforeValidator(_yes)]


class Arguments(BaseModel):
    model_config = ConfigDict(extra="ignore")

    @field_validator("*", mode="before")
    @classmethod
    def _said(cls, value: object) -> object:
        return None if isinstance(value, str) and not value.strip() else value


TenderPart = Literal[
    "summary",
    "conditions",
    "criteria",
    "requirements",
    "documents",
    "watch_points",
    "comments",
    "changes",
    "memoir",
    "missing",
    "files",
    "prices",
]


class Nothing(Arguments):
    pass


class Record(Arguments):
    what: Words = Field(description=WHAT)
    kind: SearchKind | None = Field(default=None, description="Le type de fiche, s'il est dit.")


class Tender(Arguments):
    what: Words = Field(description=WHAT)
    part: TenderPart | None = Field(
        default=None,
        description="summary : l'essentiel ; conditions : dates, montant, durée, lots, visite, "
        "plateforme ; criteria : critères de notation ; requirements : exigences du CCTP ; "
        "documents : pièces à fournir ; watch_points : avis et points de vigilance ; comments : "
        "ce que l'entreprise a commenté ; changes : ce que la dernière analyse a changé ; memoir : le mémoire et ses chapitres ; missing : ce "
        "qu'il manque ; files : les fichiers du DCE ; prices : le chiffrage.",
    )


class TenderSearch(Arguments):
    what: Words = Field(description=WHAT)
    words: Words | None = Field(
        default=None,
        description="Les mots à trouver dans les pièces, avec un synonyme s'il y en a "
        "(« pénalités retard », « reprise du personnel annexe 7 »).",
    )
    file: Words | None = Field(default=None, description="Une seule pièce : « CCTP », « RC ».")
    page: int | None = Field(default=None, ge=1, le=5000, description="Avec file : cette page.")


class Chapter(Arguments):
    what: Words = Field(description=WHAT)
    chapter: Words = Field(description="Le titre du chapitre, ou ses mots.")


PointKey = Literal[  # those of domain.analysis_points (checked by a test)
    "title",
    "buyer_name",
    "procedure",
    "amount",
    "duration",
    "submission_deadline",
    "submission_platform",
    "lots",
    "questions_deadline",
    "site_visit",
    "award_criteria",
    "memoir_requirements",
    "required_documents",
    "requirements",
    "watch_points",
]
_POINTS = "La rubrique : " + ", ".join(f"{k} ({p.label})" for k, p in POINTS.items()) + "."
Element = Annotated[str, StringConstraints(strip_whitespace=True, max_length=1500)]
_ITEM = (
    "L'élément précis dont parle la personne, recopié de l'analyse lue avant (une exigence, une "
    "pièce, un point de vigilance), ou ses mots."
)


class TenderNote(Arguments):
    what: Words = Field(description=WHAT)
    text: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)
    ] = Field(description="Ce que la personne a dit du marché, avec ses mots.")
    item: Element | None = Field(default=None, description=_ITEM)
    point: PointKey | None = Field(default=None, description=_POINTS)
    apply_now: Yes = Field(
        default=False,
        description="true si la personne demande aussi de valider : l'IA relit ce point tout de "
        "suite et le corrige.",
    )


class Rerun(Arguments):
    what: Words = Field(description=WHAT)
    comment: (
        Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]
        | None
    ) = Field(default=None, description="Ce que la personne précise sur le marché, s'il y a.")


class CommentDeed(Arguments):
    what: Words = Field(description=WHAT)
    do: Literal["validate", "keep", "remove"] = Field(
        description="validate : valider un commentaire noté, l'IA relit ce point et le corrige ; "
        "keep : « Garder ma version » quand le DCE dit autre chose ; remove : l'effacer, et "
        "annuler sa correction."
    )
    item: Element | None = Field(default=None, description=_ITEM)
    point: PointKey | None = Field(default=None, description=_POINTS)
    every: Yes = Field(default=False, description="true : tous ceux qui attendent.")


class Notices(Arguments):
    state: Literal["new", "tracked", "dismissed"] | None = Field(
        default=None,
        description="new : proposées (sinon) ; tracked : suivies ; dismissed : écartées.",
    )
    words: Words | None = Field(default=None, description="Des mots de l'objet ou l'acheteur.")
    end: Day | None = Field(default=None, description="Date limite avant ce jour, AAAA-MM-JJ.")


class Company(Arguments):
    part: Literal["papers", "profile"] = Field(
        description="papers : les attestations du coffre-fort et leurs dates ; profile : identité, "
        "équipe, matériel, certifications, références, crédits."
    )


class Listing(Arguments):
    kind: ListKind = Field(description="Le type de fiches.")
    state: str | None = Field(default=None, description="Un état : ")  # by kind, see tools
    words: Words | None = Field(default=None, description="Des mots : un client, un objet.")
    start: Day | None = None
    end: Day | None = None


class Planning(Arguments):
    start: Day | None = None
    end: Day | None = None
    person: Words | None = Field(default=None, description="Le nom d'un agent.")


class Hours(Arguments):
    month: Annotated[str, StringConstraints(pattern=r"^20\d{2}-(0[1-9]|1[0-2])$")] | None = Field(
        default=None, description="AAAA-MM, le mois en cours sinon."
    )
    person: Words | None = Field(default=None, description="Le nom d'un agent.")


class Year(Arguments):
    year: int | None = Field(default=None, ge=2000, le=2100, description="L'année en cours sinon.")


class Stock(Arguments):
    state: Literal["to_order", "to_count"] | None = Field(
        default=None, description="to_order : à commander ; to_count : à compter."
    )
    words: Words | None = Field(default=None, description="Le nom d'un article.")


class PriceList(Arguments):
    words: Words | None = Field(default=None, description="Le nom d'une prestation.")


class Screen(Arguments):
    screen: str = Field(description="L'écran à ouvrir.")  # the choices: by the rights, see tools


class QuoteLine(Arguments):
    service: Words = Field(description="La prestation, avec les mots de l'utilisateur.")
    quantity: Decimal | None = Field(default=None, gt=0, le=Decimal(10**6))
    unit: Words | None = Field(default=None, description="heure, m², forfait, passage…")
    price_euros: Decimal | None = Field(
        default=None, ge=0, le=Decimal(10**6), description="Le prix HT, seulement s'il est dicté."
    )

    @field_validator("quantity", "price_euros", mode="before")
    @classmethod
    def _comma(cls, value: object) -> object:
        return value.replace(",", ".").replace(" ", "") if isinstance(value, str) else value


class DraftQuote(Arguments):
    client: Words | None = Field(default=None, description="Le nom du client, ou sa référence.")
    title: Annotated[str, StringConstraints(strip_whitespace=True, max_length=300)] | None = Field(
        default=None, description="L'objet du devis, s'il est dit."
    )
    lines: Annotated[list[QuoteLine], Field(max_length=30)] = []

    @field_validator("lines", mode="before")
    @classmethod
    def _none(cls, value: object) -> object:
        return [] if value is None else value


Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]
ClientType = Annotated[
    Literal["company", "public", "individual"],
    Field(description="company : entreprise ; public : acheteur public ; individual : personne."),
]


class Sending(Arguments):
    what: Words = Field(description="Le devis, la facture ou la commande : " + WHAT)
    kind: Literal["quote", "invoice", "order"] | None = Field(
        default=None, description="quote : devis ; invoice : facture ; order : bon de commande."
    )
    to: Words | None = Field(
        default=None,
        description="L'adresse e-mail dite, ou le nom de la personne à qui l'envoyer chez ce "
        "client. Rien : l'adresse de sa fiche.",
    )
    note: (
        Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]
        | None
    ) = Field(default=None, description="Une phrase à ajouter au message, si elle est dite.")
    reminder: Yes = Field(
        default=False, description="true : relancer le client pour une facture pas encore payée."
    )


class FileToOpen(Arguments):
    what: Words = Field(
        description="Le devis, la facture, la commande ou le dossier dont on veut voir un "
        "fichier (" + WHAT + ") ; ou le papier de l'entreprise : Kbis, attestation URSSAF…"
    )
    kind: Literal["quote", "invoice", "order", "bid", "paper"] | None = Field(
        default=None,
        description="quote : devis ; invoice : facture ; order : bon de commande ; bid : une "
        "pièce d'un dossier ; paper : un papier du coffre-fort.",
    )
    piece: Words | None = Field(
        default=None,
        description="Pour un dossier, la pièce : CCTP, RC, bordereau, annexe 2, mémoire, DC1…",
    )
    page: int | None = Field(default=None, ge=1, description="La page à montrer.")
    words: Words | None = Field(
        default=None, description="Sinon, un ou deux mots à trouver : ouvre à leur page."
    )


class NewClient(Arguments):
    name: Words | None = Field(
        default=None, description="Le nom du client ou de l'entreprise, en lettres latines."
    )
    siret: Words | None = Field(default=None, description="Son SIRET, en chiffres, s'il est dit.")
    kind: ClientType | None = Field(
        default=None,
        description="Si la personne le dit : company, public (mairie, consulat, école…) ou "
        "individual (un particulier).",
    )
    address: Words | None = Field(default=None, description="Numéro et rue, si c'est dit.")
    postal_code: Words | None = None
    city: Words | None = Field(default=None, description="Sa ville, si elle est dite.")
    phone: Words | None = Field(default=None, description="Seulement s'il est dit.")
    email: Words | None = Field(default=None, description="Seulement s'il est dit.")
    contact_name: Words | None = Field(default=None, description="Une personne chez ce client.")
    another: Yes = Field(
        default=False, description="true : un autre client que celui du même nom, déjà là."
    )
    not_in_registry: Yes = Field(
        default=False, description="true : aucune des entreprises proposées du registre."
    )


class ClientChange(Arguments):
    what: Words = Field(description=WHAT)
    name: Words | None = Field(default=None, description="Son nouveau nom.")
    siret: Words | None = None
    kind: ClientType | None = None
    address: Words | None = Field(default=None, description="Numéro et rue.")
    postal_code: Words | None = None
    city: Words | None = None
    phone: Words | None = None
    email: Words | None = None
    contact_name: Words | None = Field(
        default=None, description="Une personne chez ce client : ajoutée, ou complétée."
    )
    contact_role: Words | None = None
    contact_phone: Words | None = None
    contact_email: Words | None = None
    note: Text | None = Field(default=None, description="Une note à écrire sur sa fiche.")
    archive: Yes = Field(default=False, description="true : l'archiver (« supprimer »).")


class DraftInvoice(Arguments):
    what: Words = Field(description="Le chantier, le devis accepté ou le contrat à facturer.")
    kind: Literal["project", "quote", "contract"] | None = None
    basis: Literal["time", "quote"] | None = Field(
        default=None,
        description="Un chantier né d'un devis : « quote » le devis, « time » le temps passé.",
    )
    part: Literal["advance", "progress", "balance"] | None = Field(
        default=None, description="Sur un devis : acompte, situation, ou solde (tout le reste)."
    )
    percent: Decimal | None = Field(default=None, gt=0, le=100)
    amount_euros: Decimal | None = Field(default=None, gt=0, le=Decimal(10**7))

    @field_validator("percent", "amount_euros", mode="before")
    @classmethod
    def _comma(cls, value: object) -> object:
        return value.replace(",", ".").replace(" ", "") if isinstance(value, str) else value


# ---------- the same, declared to a model ---------------------------------------------------


def _declared(annotation: Any) -> dict[str, Any]:
    """A type as plain JSON schema: the function calls of the voice engines take no
    reference nor alternative."""
    origin = get_origin(annotation)
    if origin is Annotated:
        return _declared(get_args(annotation)[0])
    if origin is Literal:
        return {"type": "string", "enum": list(get_args(annotation))}
    if origin is list:
        return {"type": "array", "items": _declared(get_args(annotation)[0])}
    others = [a for a in get_args(annotation) if a is not type(None)]
    if others:  # « X | None »
        return _declared(others[0])
    if isinstance(annotation, type) and issubclass(annotation, BaseModel):
        return declared(annotation)
    kinds = {int: "integer", Decimal: "number", bool: "boolean"}
    return {"type": kinds.get(annotation, "string")}


def declared(model: type[BaseModel]) -> dict[str, Any]:
    properties = {}
    for name, field in model.model_fields.items():
        described = field.description or ("AAAA-MM-JJ" if name in ("start", "end") else None)
        properties[name] = _declared(field.annotation) | (
            {"description": described} if described else {}
        )
    required = [n for n, f in model.model_fields.items() if f.is_required()]
    return {"type": "object", "properties": properties} | (
        {"required": required} if required else {}
    )
