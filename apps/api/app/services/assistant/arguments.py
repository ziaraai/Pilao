"""What each tool takes. A model gives « » or null for what it was not told: both are None."""

import re
from datetime import date, time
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
from app.schemas.vault import Kind as PaperKind

Words = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
ListKind = Literal["quote", "invoice", "contract", "project", "order", "client", "bid", "supplier"]
Day = Annotated[date, Field(description="AAAA-MM-JJ")]
WHAT = (
    "Les mots de l'utilisateur (« Dupont »), un numéro, la référence courte r-… d'une fiche, ou "
    "« ce dossier », « ce devis »… : la fiche de l'écran ouvert."
)


def _number(value: object) -> object:
    """« 1 250,50 » as a model may write it."""
    if isinstance(value, str):
        return "".join(value.replace(",", ".").split())
    return value


Figure = Annotated[Decimal, BeforeValidator(_number)]


def _clock(value: object) -> object:
    """« 8h30 », « 8 h », « 08:30 »."""
    if isinstance(value, str) and (said := _HOUR.fullmatch(value.strip().lower())):
        return f"{int(said[1]):02d}:{said[2] or '00'}"
    return value


_HOUR = re.compile(r"(\d{1,2})\s*(?:h|:)\s*(\d{2})?(?::00)?")
Clock = Annotated[time, BeforeValidator(_clock), Field(description="HH:MM")]
Minutes = Annotated[int, Field(ge=15, le=24 * 60)]


def _yes(value: object) -> object:
    """A yes as a model writes it; nothing said is a no."""
    if isinstance(value, str):
        return value.strip().lower() in ("true", "oui", "vrai", "yes", "1")
    return bool(value)


Yes = Annotated[bool, BeforeValidator(_yes)]


def _maybe(value: object) -> object:
    return None if value is None or value == "" else _yes(value)


Maybe = Annotated[bool | None, BeforeValidator(_maybe)]  # None: nothing was said of it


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


class RecordToOpen(Record):
    page: bool = Field(
        default=False,
        description="Devis, facture, commande : true seulement pour le modifier, le mettre à "
        "jour, ou si la personne dit « la page » ; sinon il s'ouvre en PDF.",
    )
    signed: Yes = Field(default=False, description="true : la copie du devis signée par le client.")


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
        "équipe, encadrement, matériel, produits, engagements, certifications, références, ce qui "
        "manque, crédits."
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


class LineChange(Arguments):
    do: Literal["add", "change", "remove"]
    line: Words | None = Field(
        default=None,
        description="change, remove : la ligne, par ses mots, son rang (« ligne 2 ») ou "
        "« toutes les lignes ».",
    )
    service: Words | None = Field(
        default=None, description="add : la prestation ; change : son nouveau nom."
    )
    quantity: Decimal | None = Field(default=None, gt=0, le=Decimal(10**6))
    unit: Words | None = Field(default=None, description="heure, m², forfait, passage…")
    price_euros: Decimal | None = Field(
        default=None, ge=0, le=Decimal(10**6), description="Le prix HT, seulement s'il est dicté."
    )
    percent: Decimal | None = Field(
        default=None, ge=-100, le=1000, description="change : son prix monte (10) ou baisse (-10)."
    )
    option: Maybe = Field(default=None, description="true : en option, hors du total du devis.")

    @field_validator("quantity", "price_euros", "percent", mode="before")
    @classmethod
    def _comma(cls, value: object) -> object:
        return _number(value)


class HoursLine(Arguments):
    line: Words = Field(description="Ses mots, son rang (« ligne 2 ») ou « toutes les lignes ».")
    section: Words | None = Field(
        default=None, description="Sa rubrique, si plusieurs lignes ont ce nom."
    )
    hours: Decimal | None = Field(
        default=None,
        gt=0,
        le=10_000,
        description="Les heures pour UNE unité de la ligne (un jour, un passage) : 2 h 30 = 2.5.",
    )
    price_euros: Decimal | None = Field(
        default=None,
        ge=0,
        le=Decimal(10**8),
        description="Le prix HT de cette unité, s'il est dit.",
    )
    quantity: Decimal | None = Field(
        default=None,
        ge=0,
        le=Decimal(10**8),
        description="La quantité, seulement si l'acheteur l'a laissée vide.",
    )
    proposed: Yes = Field(default=False, description="true : prendre les heures proposées.")
    clear: Yes = Field(default=False, description="true : vider la ligne.")

    @field_validator("hours", "price_euros", "quantity", mode="before")
    @classmethod
    def _comma(cls, value: object) -> object:
        return _number(value)


class Cadence(Arguments):
    kind: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)] = (
        Field(description="Le type de local.")
    )
    m2_per_hour: Decimal = Field(ge=Decimal("0.1"), le=100_000)

    @field_validator("m2_per_hour", mode="before")
    @classmethod
    def _comma(cls, value: object) -> object:
        return _number(value)


Surcharge = Annotated[Decimal | None, Field(ge=0, le=300)]


class TenderPrices(Arguments):
    what: Words | None = Field(
        default=None, description="Le dossier ; vide pour ne changer que le profil. " + WHAT
    )
    lines: Annotated[list[HoursLine], Field(max_length=60)] = []
    proposed_hours: Yes = Field(
        default=False,
        description="true : les lignes vides prennent les heures proposées (surfaces, cadences).",
    )
    cadences: Annotated[list[Cadence], Field(max_length=20)] = []
    rate_euros: Decimal | None = Field(
        default=None, gt=0, le=1000, description="Le taux horaire HT, pour ce dossier."
    )
    in_profile: Yes = Field(default=False, description="true : ce taux pour tous les dossiers.")
    profile_rate: Yes = Field(default=False, description="true : revenir au taux du profil.")
    night_percent: Surcharge = Field(default=None, description="La majoration du profil.")
    sunday_percent: Surcharge = None
    holiday_percent: Surcharge = None
    raise_percent: Decimal | None = Field(
        default=None, ge=-90, le=300, description="Tous les prix montent (10) ou baissent (-10)."
    )
    set_aside: Words | None = Field(
        default=None, description="Une rubrique que l'entreprise ne chiffre pas."
    )
    take_back: Words | None = Field(default=None, description="Une rubrique à chiffrer de nouveau.")
    step: Literal["read", "read_surfaces", "file", "quote"] | None = Field(
        default=None,
        description="read : lire le fichier de prix ; read_surfaces : lire les surfaces du DCE ; "
        "file : remplir le fichier de l'acheteur et l'ouvrir ; quote : préparer le devis d'une "
        "consultation.",
    )
    file: Words | None = Field(default=None, description="Le fichier de prix, s'il y en a deux.")
    quote_lines: Annotated[list[QuoteLine], Field(max_length=30)] = Field(
        default=[], description="Avec quote, sans fichier de prix : ce que le devis contient."
    )
    undo: Yes = Field(default=False, description="true : annuler la dernière modification.")

    @field_validator(
        "rate_euros",
        "night_percent",
        "sunday_percent",
        "holiday_percent",
        "raise_percent",
        mode="before",
    )
    @classmethod
    def _comma(cls, value: object) -> object:
        return _number(value)

    @field_validator("lines", "cadences", "quote_lines", mode="before")
    @classmethod
    def _none(cls, value: object) -> object:
        return [] if value is None else value


class DraftChange(Arguments):
    what: Words = Field(description="Le devis ou la facture. " + WHAT)
    kind: Literal["quote", "invoice"] | None = None
    changes: Annotated[list[LineChange], Field(max_length=30)] = []
    discount_percent: Decimal | None = Field(
        default=None,
        ge=0,
        le=100,
        description="La remise en %, à la place de l'ancienne ; 0 : sans.",
    )
    discount_euros: Decimal | None = Field(
        default=None, ge=0, le=Decimal(10**7), description="La remise en euros."
    )
    total_euros: Decimal | None = Field(
        default=None,
        gt=0,
        le=Decimal(10**8),
        description="Le total voulu : Pilao calcule la remise.",
    )
    with_vat: Yes = Field(default=False, description="true : ce total ou cette remise est TTC.")
    vat_percent: Decimal | None = Field(default=None, ge=0, le=100, description="La TVA en %.")
    title: Annotated[str, StringConstraints(strip_whitespace=True, max_length=300)] | None = Field(
        default=None, description="Son nouvel objet."
    )
    validity_days: int | None = Field(
        default=None, ge=1, le=365, description="Devis : valable tant de jours."
    )
    global_price: Maybe = Field(
        default=None, description="Devis. true : montrer seulement le prix global."
    )
    client: Words | None = Field(default=None, description="Le nouveau client, s'il change.")
    undo: Yes = Field(default=False, description="true : annuler la dernière modification.")

    @field_validator(
        "discount_percent", "discount_euros", "total_euros", "vat_percent", mode="before"
    )
    @classmethod
    def _comma(cls, value: object) -> object:
        return _number(value)

    @field_validator("changes", mode="before")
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


class QuoteFile(Arguments):
    file: Words | None = Field(
        default=None,
        description="La référence r-… du fichier joint, ou son nom. Rien : le dernier joint.",
    )
    save: Maybe = Field(
        default=None, description="true : la personne demande de l'enregistrer, de l'ajouter."
    )
    send: Maybe = Field(
        default=None,
        description="true : elle demande de l'envoyer au client ; false : elle ne le veut plus.",
    )
    to: Words | None = Field(default=None, description="L'adresse e-mail dite pour l'envoi.")
    client: Words | None = Field(
        default=None, description="À qui est ce devis, si la personne le dit : un nom, ou r-…."
    )
    another: Maybe = Field(
        default=None, description="true : un nouveau client, pas celui du nom proche déjà là."
    )
    issued_on: Day | None = Field(
        default=None, description="La date du devis, si la personne la dit : AAAA-MM-JJ."
    )
    title: Words | None = Field(default=None, description="Son objet, si la personne le dit.")
    number: Words | None = Field(default=None, description="Son numéro, si la personne le dit.")
    stage: Literal["sent", "accepted"] | None = Field(
        default=None, description="S'il a déjà été envoyé (sent) ou accepté (accepted) avant."
    )
    read_again: Maybe = Field(
        default=None, description="true : le relire après un échec (1 crédit)."
    )
    drop: Maybe = Field(default=None, description="true : elle ne veut pas garder ce fichier.")


class FilesToPlace(Arguments):
    files: Annotated[list[Words], Field(max_length=10)] = Field(
        default=[], description="Leurs références r-… ; vide : ceux qui viennent d'être joints."
    )
    place: Literal["vault", "tender", "library", "quote", "profile", "form"] | None = Field(
        default=None,
        description="vault : le coffre-fort (Kbis, attestation, assurance, certificat) ; tender : "
        "les pièces d'un dossier (DCE) ; library : les documents qui servent aux mémoires (ancien "
        "mémoire, plan type, fiche technique) ; quote : un devis ; profile : une machine, un "
        "produit ou un CV, lu pour remplir le profil ; form : le Word à cases jaunes de Pilao, "
        "rempli. Vide : Pilao le reconnaît.",
    )
    line: Literal["equipment", "product", "person"] | None = Field(
        default=None, description="Pour profile : une machine, un produit d'entretien, un CV."
    )
    what: Words | None = Field(default=None, description="Pour tender, le dossier. " + WHAT)
    new_version: Yes = Field(
        default=False,
        description="true : l'acheteur a tout renvoyé, c'est une nouvelle version du DCE ; false : "
        "des pièces en plus.",
    )
    kind: PaperKind | None = Field(
        default=None, description="Pour vault, le papier, si la personne le dit."
    )
    issued_on: Day | None = Field(
        default=None, description="Pour vault, sa date, si elle est dite."
    )
    valid_until: Day | None = Field(
        default=None, description="Pour vault, la fin de validité, si elle est dite."
    )
    drop: Yes = Field(default=False, description="true : la personne ne veut pas les garder.")

    @field_validator("files", mode="before")
    @classmethod
    def _none(cls, value: object) -> object:
        return [] if value is None else value


class FileToRead(Arguments):
    file: Words | None = Field(
        default=None, description="Sa référence r-…, ou son nom. Vide : le dernier joint."
    )
    words: Words | None = Field(
        default=None, description="Ce qu'on y cherche ; vide : comment il commence."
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
    signed: Yes = Field(default=False, description="true : la copie du devis signée par le client.")


class WebSearch(Arguments):
    question: Words = Field(
        description="Ce qu'il faut trouver, en une phrase complète, avec la ville (« adresse et "
        "téléphone du consulat d'Algérie à Saint-Étienne »). Rien d'autre de l'entreprise ni de "
        "ses clients."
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
    address: Words | None = Field(
        default=None, description="Numéro et rue, si c'est dit ou trouvé avec search_web."
    )
    postal_code: Words | None = None
    city: Words | None = Field(default=None, description="Sa ville, si elle est dite ou trouvée.")
    phone: Words | None = Field(default=None, description="Seulement s'il est dit ou trouvé.")
    email: Words | None = Field(default=None, description="Seulement s'il est dit ou trouvé.")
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
    what: Words = Field(
        description="Le chantier, le devis accepté ou le contrat à facturer ; avec lines, le "
        "client."
    )
    lines: Annotated[list[QuoteLine], Field(max_length=30)] = Field(
        default=[], description="Une facture libre, sans devis ni contrat : ce qui est facturé."
    )
    title: Annotated[str, StringConstraints(strip_whitespace=True, max_length=300)] | None = Field(
        default=None, description="Avec lines, son objet s'il est dit."
    )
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

    @field_validator("lines", mode="before")
    @classmethod
    def _none(cls, value: object) -> object:
        return [] if value is None else value

    @field_validator("percent", "amount_euros", mode="before")
    @classmethod
    def _comma(cls, value: object) -> object:
        return value.replace(",", ".").replace(" ", "") if isinstance(value, str) else value


class QuoteStep(Arguments):
    what: Words = Field(description=WHAT)
    step: Literal[
        "link",
        "sent",
        "accepted",
        "lost",
        "draft",
        "answered",
        "copy",
        "delete",
        "project",
        "contract",
    ] = Field(
        description="link : l'envoyer au client par SMS ou WhatsApp ; sent : remis au client "
        "autrement que par Pilao ; accepted ; lost ; draft : le remettre en brouillon ; answered : "
        "la personne a répondu aux questions du client ; copy : en faire un nouveau, pareil ; "
        "delete : supprimer un brouillon ; project : planifier son chantier ; contract : en faire "
        "un contrat d'entretien."
    )
    reason: Literal["price", "delay", "competitor", "no_follow_up", "other"] | None = Field(
        default=None,
        description="Perdu parce que… price : trop cher ; delay : délai ; competitor : un "
        "concurrent ; no_follow_up : sans suite ; other.",
    )


class InvoiceStep(Arguments):
    what: Words = Field(description=WHAT)
    step: Literal["issue", "paid", "unpaid", "sent", "cancel", "copy", "delete"] = Field(
        description="issue : l'émettre (numéro définitif) ; paid : noter un paiement reçu ; "
        "unpaid : enlever le dernier paiement noté ; "
        "sent : remise autrement que par Pilao ; cancel : l'annuler par un avoir ; copy ; "
        "delete : supprimer un brouillon."
    )
    amount_euros: Decimal | None = Field(
        default=None, gt=0, le=Decimal(10**8), description="Reçu, TTC. Rien : tout le reste dû."
    )
    method: Literal["transfer", "cheque", "cash", "card", "direct_debit"] | None = Field(
        default=None, description="virement, chèque, espèces, carte, prélèvement."
    )
    day: Day | None = Field(default=None, description="Le jour du paiement. Rien : aujourd'hui.")

    @field_validator("amount_euros", mode="before")
    @classmethod
    def _comma(cls, value: object) -> object:
        return _number(value)


class ArticleCount(Arguments):
    article: Words
    quantity: Decimal = Field(ge=0, le=Decimal(10**6))

    @field_validator("quantity", mode="before")
    @classmethod
    def _comma(cls, value: object) -> object:
        return _number(value)


class OrderStep(Arguments):
    step: Literal[
        "prepare", "place", "received", "correct", "close", "sent", "edit", "cancel", "delete"
    ] = Field(
        description="prepare : préparer les commandes de ce qui manque au stock ; place : la "
        "passer ; received : arrivée, en entier ou les lines données ; correct : corriger ce qui "
        "est noté reçu ; close : le reste ne viendra pas ; sent : commandée autrement que par "
        "Pilao ; edit : sa date ou sa note ; cancel ; delete : supprimer un brouillon."
    )
    what: Words | None = Field(default=None, description="La commande. " + WHAT)
    lines: Annotated[list[ArticleCount], Field(max_length=50)] = []
    day: Day | None = Field(default=None, description="edit : la livraison souhaitée.")
    note: Text | None = None

    @field_validator("lines", mode="before")
    @classmethod
    def _none(cls, value: object) -> object:
        return [] if value is None else value


class OrderItem(Arguments):
    article: Words = Field(description="L'article, avec les mots de la personne.")
    quantity: Decimal | None = Field(default=None, gt=0, le=Decimal(10**6))
    unit: Words | None = Field(default=None, description="rouleau, bidon, boîte… si c'est dit.")
    price_euros: Decimal | None = Field(
        default=None,
        ge=0,
        le=Decimal(10**5),
        description="Le prix HT, seulement s'il est dicté ; 0 si la personne ne le connaît pas.",
    )
    remove: Yes = Field(default=False, description="true : retirer cette ligne du brouillon.")

    @field_validator("quantity", "price_euros", mode="before")
    @classmethod
    def _comma(cls, value: object) -> object:
        return _number(value)


class NewOrder(Arguments):
    supplier: Words | None = Field(default=None, description="Le fournisseur, s'il est dit.")
    lines: Annotated[list[OrderItem], Field(max_length=50)] = []
    order: Words | None = Field(
        default=None, description="Un bon en brouillon à corriger, au lieu d'un nouveau."
    )
    project: Words | None = Field(
        default=None, description="Le chantier où livrer, si c'est dit ; sinon au dépôt."
    )
    day: Day | None = Field(default=None, description="La livraison souhaitée.")
    note: Text | None = None

    @field_validator("lines", mode="before")
    @classmethod
    def _none(cls, value: object) -> object:
        return [] if value is None else value


class SupplierChange(Arguments):
    step: Literal["create", "edit", "archive"]
    what: Words = Field(description="Le fournisseur ; create : le nom à lui donner.")
    name: Words | None = Field(default=None, description="edit : son nouveau nom.")
    contact_name: Words | None = None
    phone: Words | None = None
    email: Words | None = None
    delay_days: int | None = Field(
        default=None, ge=0, le=365, description="Son délai de livraison, en jours."
    )
    note: Text | None = None


class StockChange(Arguments):
    what: Words = Field(description="Le nom de l'article.")
    counted: Decimal | None = Field(default=None, ge=0, description="Compté : ce qu'il y a.")
    added: Decimal | None = Field(default=None, gt=0, description="Ajouté au stock.")
    removed: Decimal | None = Field(default=None, gt=0, description="Sorti du stock.")

    @field_validator("counted", "added", "removed", mode="before")
    @classmethod
    def _comma(cls, value: object) -> object:
        return _number(value)


class WorkStep(Arguments):
    what: Words = Field(description="Le chantier ou le contrat. " + WHAT)
    step: Literal["finish", "cancel", "reopen", "pause", "resume", "stop", "delete"] = Field(
        description="Un chantier : finish (terminé), cancel ou reopen (rouvrir). Un contrat : "
        "pause, resume (reprendre) ou stop (arrêté). delete : créé par erreur, à supprimer."
    )


class NewProject(Arguments):
    client: Words = Field(description="Le client, déjà dans Pilao. " + WHAT)
    title: Words = Field(description="Ce qu'il y a à faire.")
    day: Day | None = Field(default=None, description="Son premier passage.")
    time: Clock | None = None
    minutes: Minutes | None = None
    agents: list[Words] = Field(default_factory=list, max_length=20)


class NewContract(Arguments):
    client: Words = Field(description="Le client, déjà dans Pilao. " + WHAT)
    title: Words = Field(description="La prestation : « Entretien des bureaux ».")
    amount_euros: Decimal | None = Field(default=None, gt=0, le=Decimal(10**8), description="HT.")
    per: Literal["month", "quarter", "year"] | None = Field(
        default=None, description="Ce montant est par mois, par trimestre ou par an."
    )
    start: Day | None = None
    end: Day | None = None
    times: int | None = Field(default=None, ge=1, le=1000, description="Passages : combien…")
    times_per: Literal["week", "month", "year"] | None = Field(
        default=None, description="… par semaine, par mois ou par an."
    )

    @field_validator("amount_euros", mode="before")
    @classmethod
    def _comma(cls, value: object) -> object:
        return _number(value)


class VisitStep(Arguments):
    step: Literal["move", "cancel", "restore", "done", "add"] = Field(
        description="move : changer le jour, l'heure, la durée ou les agents ; cancel ; "
        "restore : le rétablir ; done : fait ; add : ajouter un passage à un chantier ou un "
        "contrat."
    )
    what: Words | None = Field(default=None, description="Le client, le chantier ou le contrat.")
    day: Day | None = Field(default=None, description="Le jour du passage dont on parle.")
    person: Words | None = Field(default=None, description="L'agent qui y est prévu.")
    new_day: Day | None = None
    new_time: Clock | None = None
    minutes: Minutes | None = Field(default=None, description="Sa durée, en minutes.")
    agents: list[Words] = Field(
        default_factory=list, max_length=20, description="Les agents qui y vont désormais."
    )


class NewAgent(Arguments):
    name: Words = Field(description="Prénom et nom.")
    phone: Words | None = None
    role: Words | None = Field(default=None, description="« Agent d'entretien »…")


class NewProduct(Arguments):
    name: Words
    unit: Words | None = Field(default=None, description="litre, bidon, boîte, u…")
    quantity: Decimal | None = Field(default=None, ge=0, description="Ce qu'il y a en stock.")
    cost_euros: Decimal | None = Field(default=None, ge=0, le=Decimal(10**6))

    @field_validator("quantity", "cost_euros", mode="before")
    @classmethod
    def _comma(cls, value: object) -> object:
        return _number(value)


# ---------- the tenders ----------------------------------------------------------------------


class NewTender(Arguments):
    title: Words
    buyer: Words | None = None
    day: Day | None = Field(default=None, description="La date limite de remise.")
    time: Clock | None = Field(default=None, description="Son heure.")
    reference: Words | None = None
    consultation: Yes = Field(
        default=False, description="true : une entreprise demande un devis, pas un marché public."
    )


class TenderChange(Arguments):
    what: Words = Field(description="Le dossier. " + WHAT)
    status: Literal["to_review", "in_progress", "submitted", "won", "lost", "dropped"] | None = (
        Field(
            default=None,
            description="to_review : à étudier ; in_progress : on répond ; submitted : offre "
            "déposée ; won ; lost ; dropped : on ne répond pas.",
        )
    )
    amount_euros: Decimal | None = Field(
        default=None, gt=0, le=Decimal(10**10), description="Le montant HT de l'offre déposée."
    )
    day: Day | None = Field(default=None, description="Sa nouvelle date limite.")
    time: Clock | None = None
    title: Words | None = Field(default=None, description="Son nouvel intitulé.")
    buyer: Words | None = None
    reference: Words | None = None

    @field_validator("amount_euros", mode="before")
    @classmethod
    def _comma(cls, value: object) -> object:
        return _number(value)


class TenderWork(Arguments):
    what: Words = Field(description="Le dossier. " + WHAT)
    step: Literal[
        "get_dce", "prepare_memoir", "write_memoir", "forms", "pdf", "word", "zip", "frame"
    ] = Field(
        description="get_dce : récupérer le DCE ; prepare_memoir : préparer le plan du mémoire ; "
        "write_memoir : le rédiger (crédits) ; forms : préparer DC1, DC2, listes et planning, "
        "remplir l'acte d'engagement de l'acheteur ; "
        "pdf, word : le mémoire en PDF ou en Word ; zip : tout le dossier de réponse ; frame : "
        "le cadre de l'acheteur rempli."
    )
    form: (
        Literal[
            "dc1",
            "dc2",
            "staff_list",
            "equipment_list",
            "references_list",
            "planning",
            "commitment",
        ]
        | None
    ) = Field(
        default=None,
        description="Avec forms, un seul document ; commitment : l'acte d'engagement.",
    )
    lot: Words | None = Field(
        default=None, description="Avec commitment, le lot, si le DCE a un acte par lot."
    )


class ChapterRewrite(Arguments):
    what: Words = Field(description="Le dossier. " + WHAT)
    chapter: Words = Field(description="Le titre ou des mots du titre du chapitre.")
    instruction: Text | None = Field(default=None, description="Ce qu'il faut y changer.")


class MemoirChange(Arguments):
    what: Words = Field(description="Le dossier. " + WHAT)
    change: Text | None = Field(
        default=None, description="Ce qu'il faut changer, avec les mots de la personne."
    )
    passage: Text | None = Field(
        default=None, description="Des mots du passage, comme le mémoire les écrit."
    )
    chapter: Words | None = Field(default=None, description="Le titre du chapitre, s'il est dit.")
    everywhere: Yes = Field(
        default=False, description="« Partout » : tous les chapitres qui parlent de `passage`."
    )
    file: Words | None = Field(
        default=None,
        description="Le fichier joint dont il faut se servir, par sa référence.",
    )
    undo: Yes = Field(default=False, description="Annuler la dernière correction du mémoire.")


class Filled(Arguments):
    missing: Words = Field(description="Le manque, comme read_tender l'écrit : « Lieu et date ».")
    answer: Text | None = Field(
        default=None,
        description="La réponse de la personne. Une case à cocher : les mots du choix, "
        "seulement si la personne l'a dit.",
    )
    remove: Yes = Field(
        default=False,
        description="true : l'entreprise ne l'a pas (retire la phrase du mémoire) ou reprend sa "
        "réponse.",
    )
    accept: Yes = Field(
        default=False, description="true : la personne accepte l'engagement ou la valeur proposée."
    )
    keep: bool | None = Field(
        default=None,
        description="Garder la réponse pour les prochains dossiers : true ou false si la personne "
        "l'a dit, sinon rien.",
    )


class MissingFilled(Arguments):
    what: Words = Field(description="Le dossier. " + WHAT)
    answers: list[Filled] = Field(
        min_length=1, max_length=30, description="Toutes les réponses données, en une fois."
    )


class Reminder(Arguments):
    """« Rappelle-moi d'appeler Dupont lundi »."""

    text: Words = Field(description="Ce qu'il faut rappeler : « Appeler le comptable ».")
    day: Day | None = Field(default=None, description="Le jour dit, AAAA-MM-JJ.")
    time: Clock | None = Field(default=None, description="L'heure dite, HH:MM.")
    in_minutes: int | None = Field(
        default=None, ge=1, le=60 * 24 * 7, description="« dans une heure » : 60."
    )
    what: Words | None = Field(
        default=None, description="La fiche dont il s'agit, si elle est nommée ou à l'écran."
    )


class ReminderChange(Arguments):
    which: Words | None = Field(
        default=None, description="Des mots du rappel, ou sa référence r-… ; rien s'il est seul."
    )
    done: Yes = Field(default=False, description="C'est fait.")
    cancel: Yes = Field(default=False, description="Ne plus le rappeler.")
    day: Day | None = Field(default=None, description="Le nouveau jour, AAAA-MM-JJ.")
    time: Clock | None = Field(default=None, description="La nouvelle heure, HH:MM.")
    in_minutes: int | None = Field(default=None, ge=1, le=60 * 24 * 7)


class Memory(Arguments):
    text: str | None = Field(
        default=None,
        max_length=300,
        description="Ce qu'il faut retenir, en une phrase, avec les mots de la personne.",
    )
    forget: Words | None = Field(
        default=None, description="À la place : des mots de ce qu'il faut oublier."
    )


class NoticeStep(Arguments):
    what: Words = Field(description="Des mots de l'annonce : son objet ou l'acheteur.")
    step: Literal["follow", "dismiss", "restore"] = Field(
        description="follow : la suivre (ouvre un dossier) ; dismiss : l'écarter ; restore."
    )
    reason: Words | None = Field(default=None, description="Pourquoi on l'écarte.")


class WhoWon(Arguments):
    what: Words = Field(
        description="Le dossier (ses mots ou sa référence), ou des mots d'une annonce : son "
        "objet, l'acheteur."
    )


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


_USUAL = {
    **dict.fromkeys(("start", "end", "day", "new_day"), "AAAA-MM-JJ"),
    **dict.fromkeys(("time", "new_time"), "HH:MM"),
    "minutes": "Sa durée en minutes : 2 heures = 120.",
}


def declared(model: type[BaseModel]) -> dict[str, Any]:
    properties = {}
    for name, field in model.model_fields.items():
        described = field.description or _USUAL.get(name)
        properties[name] = _declared(field.annotation) | (
            {"description": described} if described else {}
        )
    required = [n for n, f in model.model_fields.items() if f.is_required()]
    return {"type": "object", "properties": properties} | (
        {"required": required} if required else {}
    )
