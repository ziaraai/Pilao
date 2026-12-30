"""Pre-filled documents of a bid (US-4.5): DC1, DC2, means, references, schedule outline.

Pure functions from a :class:`FormData` snapshot to a Word document. Everything comes from
the company's profile or from the analysed DCE (with its source); whatever is missing is
written ``[À COMPLÉTER : …]``. Boxes the company must tick itself (alone or grouped,
receivership, subcontracting) are left empty until it says which one (``answers``, ADR-078);
the sworn statement and the signature always are: Pilao never attests on its behalf.

DC1 and DC2 follow the headings of the forms of the Direction des affaires juridiques
(DAJ) of the Ministry of the Economy; question Q12 tracks their check against the official
version in force.
"""

from dataclasses import dataclass, field
from datetime import date
from typing import Protocol

from app.domain.form_lines import HEADCOUNT, STAFF
from app.domain.headcount import people
from app.domain.vault import PERSON
from app.exports.docx_builder import DocBuilder, todo

MONTHS = [
    "janvier",
    "février",
    "mars",
    "avril",
    "mai",
    "juin",
    "juillet",
    "août",
    "septembre",
    "octobre",
    "novembre",
    "décembre",
]
# Boxes the company ticks: what each one asks
CANDIDACY = "candidature pour tout le marché ou pour des lots (case à cocher)"
ALONE = "candidat seul ou groupement (case à cocher)"
GROUPING = "groupement conjoint ou solidaire (case à cocher)"
RECEIVERSHIP = "redressement judiciaire, oui ou non (case à cocher)"
SUBCONTRACTING = "sous-traitance envisagée ou non (case à cocher)"
CLEANING_TRADES = {"nettoyage_locaux", "vitrerie", "remise_en_etat", "hygiene"}
PROOF_LABELS = {
    "kbis": "Extrait Kbis",
    "rne_certificate": "Attestation d'immatriculation au RNE",
    "urssaf_vigilance": "Attestation de vigilance URSSAF",
    "tax_compliance": "Attestation de régularité fiscale",
    "cibtp_certificate": "Certificat CIBTP",
    "insurance_rc_pro": "Attestation d'assurance responsabilité civile professionnelle",
    "insurance_decennale": "Attestation d'assurance décennale",
    "qualification": "Qualification / certification",
    "person_certificate": "Attestation d'une personne",
    "other": "Autre document",
}


class Paper(Protocol):
    @property
    def kind(self) -> str: ...
    @property
    def training(self) -> str | None: ...
    @property
    def person_name(self) -> str | None: ...


def proof_label(paper: Paper) -> str:
    """« Attestation de vigilance URSSAF », « SST (Ana Silva) »."""
    if paper.kind == PERSON and paper.training:
        return f"{paper.training} ({paper.person_name})" if paper.person_name else paper.training
    return PROOF_LABELS.get(paper.kind, paper.kind)


@dataclass(frozen=True)
class Sourced:
    value: str | None
    source: str | None = None  # "DCE/RC.pdf p. 2"


@dataclass(frozen=True)
class Company:
    name: str
    siret: str
    siren: str
    vat_number: str
    legal_form: str | None = None
    address: str | None = None
    naf_code: str | None = None
    phone: str | None = None
    email: str | None = None
    signatory_name: str | None = None
    signatory_role: str | None = None
    headcount: int | None = None  # its total, said by the company
    team_doubtful: bool = False  # the lines may count someone twice (domain/headcount.py)
    register_range: str | None = None  # « 10 à 19 salariés »


@dataclass(frozen=True)
class ReferenceRow:
    client: str
    public: bool
    title: str
    location: str | None
    year: int | None
    amount_cents: int | None
    duration_months: int | None
    description: str | None
    surface_m2: int | None = None
    sector: str | None = None
    contact: str | None = None  # only when the client agreed to be cited


@dataclass(frozen=True)
class LeaderRow:
    role: str
    name: str | None  # None: the person has not agreed to be named
    job_title: str | None
    years_total: int | None
    years_company: int | None
    diplomas: str | None
    worksites: str | None


@dataclass(frozen=True)
class StaffRow:
    qualification: str
    count: int
    status: str | None
    description: str | None


@dataclass(frozen=True)
class MachineRow:
    name: str
    category: str | None
    quantity: int | None
    brand: str | None = None
    model: str | None = None
    noise_db: int | None = None
    last_check_on: date | None = None
    ownership: str | None = None  # « En propriété »


@dataclass(frozen=True)
class ProductRow:
    name: str
    brand: str | None
    reference: str | None
    usage: str | None
    standard: str | None
    sheet_date: date | None


@dataclass
class FormData:
    company: Company
    buyer: Sourced
    title: Sourced
    reference: str | None = None
    lot: str | None = None
    lots: list[str] = field(default_factory=list)
    deadline: Sourced = field(default_factory=lambda: Sourced(None))
    duration: Sourced = field(default_factory=lambda: Sourced(None))
    site_visit: Sourced = field(default_factory=lambda: Sourced(None))
    revenues_cents: list[int | None] = field(default_factory=list)  # N-1, N-2, N-3
    activity_cents: list[int | None] = field(default_factory=list)  # the part of this trade
    leaders: list[LeaderRow] = field(default_factory=list)
    staff: list[StaffRow] = field(default_factory=list)
    trainings: list[tuple[str, int]] = field(default_factory=list)  # « SST », 3 people
    equipment: list[MachineRow] = field(default_factory=list)
    products: list[ProductRow] = field(default_factory=list)
    certifications: list[tuple[str, str | None, date | None]] = field(default_factory=list)
    references: list[ReferenceRow] = field(default_factory=list)
    proofs: list[tuple[str, date | None]] = field(default_factory=list)  # usable vault docs
    trades: list[str] = field(default_factory=list)
    brand_color: str | None = None
    logo: bytes | None = None
    # what the company said for this dossier, by marker_key (ADR-078)
    answers: dict[str, str] = field(default_factory=dict)


def eur(cents: int | None) -> str | None:
    if cents is None:
        return None
    return f"{round(cents / 100):,}".replace(",", " ") + " € HT"


def french_date(d: date | None) -> str | None:
    return f"{d.day} {MONTHS[d.month - 1]} {d.year}" if d else None


def _builder(data: FormData, title: str, subtitle: str) -> DocBuilder:
    b = DocBuilder(
        brand_color=data.brand_color,
        logo=data.logo,
        company=data.company.name,
        answers=data.answers,
    )
    b.header_footer(data.company.name, "Document pré-rempli par Pilao, à vérifier")
    b.title(title, subtitle)
    return b


def _tender(b: DocBuilder, data: FormData) -> None:
    b.heading("Identification de l'acheteur")
    b.field("Acheteur", data.buyer.value, "nom de l'acheteur", data.buyer.source)
    b.heading("Objet de la consultation")
    b.field("Objet", data.title.value, "objet de la consultation", data.title.source)
    b.field("Référence de la consultation", data.reference, "référence donnée par l'acheteur")


def _identity(b: DocBuilder, c: Company, vat: bool = False) -> None:
    b.field("Dénomination sociale", c.name, "dénomination sociale")
    b.field("Forme juridique", c.legal_form, "forme juridique")
    b.field("Adresse du siège", c.address, "adresse du siège social")
    b.field("SIRET", c.siret, "numéro SIRET")
    b.field("Code NAF", c.naf_code, "code NAF")
    if vat:
        b.field("N° de TVA intracommunautaire (calculé depuis le SIREN)", c.vat_number, "TVA")
    b.field("Téléphone", c.phone, "téléphone (Profil > Identité)")
    b.field("Adresse électronique", c.email, "adresse électronique (Profil > Identité)")


def _signature(b: DocBuilder, c: Company) -> None:
    b.heading("Signature")
    signatory = ", ".join(x for x in (c.signatory_name, c.signatory_role) if x) or None
    b.field(
        "Nom, prénom et qualité du signataire",
        signatory,
        "personne habilitée à engager l'entreprise",
    )
    b.field("Lieu et date", None, "lieu et date de signature")
    b.paragraph("Signature :")
    b.paragraph()
    b.note("À signer par une personne habilitée à engager l'entreprise.")


def dc1(data: FormData) -> DocBuilder:
    b = _builder(data, "DC1 — Lettre de candidature", data.title.value or "")
    b.note(
        "Pré-rempli par Pilao d'après votre profil et le DCE, sur la trame du formulaire DC1 "
        "du ministère de l'Économie. Vérifiez-le, complétez les « [À COMPLÉTER] », cochez les "
        "cases et signez. Si l'acheteur impose son propre formulaire ou le DUME, utilisez-le."
    )
    _tender(b, data)
    b.heading("Objet de la candidature")
    b.paragraph("La candidature est présentée :")
    if data.lots:
        every = ("pour le marché public (sans lot)", "pour tous les lots")
        for_what = b.choice(CANDIDACY, "Candidature présentée", (*every, *data.lots), several=True)
    else:
        every = ("pour le marché public", "pour un ou plusieurs lots")
        for_what = b.choice(CANDIDACY, "Candidature présentée", every)
    lots = "\n".join(o for o in for_what if o in data.lots)
    without = "sans objet" if every[0] in for_what else None
    b.field("Lot visé", lots or without or data.lot, "lot(s) visé(s), le cas échéant")
    b.heading("Présentation du candidat")
    alone = ("Le candidat se présente seul", "Le candidat est un groupement d'entreprises")
    if alone[1] in b.choice(ALONE, "Seul ou en groupement", alone):
        b.paragraph("Forme du groupement :")
        b.choice(GROUPING, "Forme du groupement", ("conjoint", "solidaire"))
    else:
        b.paragraph("En cas de groupement :")
        b.checkboxes("conjoint", "solidaire")
    b.heading("Identification du candidat")
    _identity(b, data.company)
    b.heading("Engagements du candidat")
    b.paragraph(
        "☐ Le candidat déclare sur l'honneur n'entrer dans aucun des cas d'interdiction de "
        "soumissionner prévus aux articles L. 2141-1 à L. 2141-5 et L. 2141-7 à L. 2141-11 du "
        "code de la commande publique, et être en règle au regard des articles L. 5212-1 à "
        "L. 5212-11 du code du travail concernant l'emploi des travailleurs handicapés."
    )
    b.note("Cette déclaration engage l'entreprise : c'est à elle de cocher la case.")
    _signature(b, data.company)
    return b


def dc2(data: FormData) -> DocBuilder:
    b = _builder(data, "DC2 — Déclaration du candidat", data.title.value or "")
    b.note(
        "Pré-rempli par Pilao d'après votre profil, sur la trame du formulaire DC2 du ministère "
        "de l'Économie. Les mêmes données servent à remplir le DUME en ligne si l'acheteur le "
        "demande."
    )
    _tender(b, data)
    b.heading("Identification du candidat")
    _identity(b, data.company, vat=True)
    b.heading("Situation juridique")
    b.paragraph("Le candidat est-il en redressement judiciaire ?")
    b.choice(RECEIVERSHIP, "Redressement judiciaire", ("Oui (joindre la copie du jugement)", "Non"))
    b.heading("Capacité économique et financière")
    revenues = (data.revenues_cents + [None, None, None])[:3]
    activity = (data.activity_cents + [None, None, None])[:3]
    b.table(
        ["Exercice", "Chiffre d'affaires global HT", "Part concernant l'objet du marché"],
        [
            [
                f"N-{i + 1} (du … au …)",
                eur(cents) or todo(f"chiffre d'affaires N-{i + 1}"),
                eur(activity[i])
                or todo(f"part du chiffre d'affaires N-{i + 1} pour ce type de prestations"),
            ]
            for i, cents in enumerate(revenues)
        ],
        widths_cm=(4.5, 6, 6),
    )
    b.heading("Capacité technique et professionnelle")
    _headcount(b, data)
    total = _added(data)
    b.field(
        "Moyens humains déclarés",
        (
            f"{people(total)} (détail dans la liste des moyens humains)"
            if total is not None
            else "détail dans la liste des moyens humains" if data.staff else None
        ),
        STAFF,
    )
    if data.company.headcount is None:  # a total given says more
        b.field("Tranche d'effectif (répertoire SIRENE)", data.company.register_range, "effectif")
    b.field(
        "Moyens matériels",
        (
            f"{len(data.equipment)} équipement{'s' if len(data.equipment) > 1 else ''} "
            "(détail dans la liste des moyens matériels)"
            if data.equipment
            else None
        ),
        "moyens matériels (Profil > Matériel)",
    )
    if data.certifications:
        b.paragraph("Certifications et qualifications :", bold=True)
        b.bullets(
            [
                name
                + (f" n° {number}" if number else "")
                + (f", valable jusqu'au {french_date(until)}" if until else "")
                for name, number, until in data.certifications
            ]
        )
    b.field(
        "Références",
        (
            f"{len(data.references)} référence{'s' if len(data.references) > 1 else ''} "
            "(liste des références jointe)"
            if data.references
            else None
        ),
        "références de prestations similaires (Profil > Références)",
    )
    b.heading("Documents de preuve disponibles")
    if data.proofs:
        b.bullets(
            [
                PROOF_LABELS.get(kind, kind)
                + (f", valable jusqu'au {french_date(until)}" if until else "")
                for kind, until in data.proofs
            ]
        )
    else:
        b.paragraph(todo("attestations à jour (coffre-fort)"))
    b.heading("Sous-traitance")
    b.choice(
        SUBCONTRACTING,
        "Sous-traitance",
        (
            "Le candidat n'envisage pas de sous-traiter",
            "Le candidat envisage de sous-traiter (joindre un DC4 par sous-traitant)",
        ),
    )
    _signature(b, data.company)
    return b


def _table(b: DocBuilder, columns: list[tuple[str, float]], rows: list[list[str]]) -> None:
    """The table without the columns nothing fills, the others sharing the width."""
    kept = [j for j in range(len(columns)) if j == 0 or any(row[j] for row in rows)]
    room = sum(width for _, width in columns) / sum(columns[j][1] for j in kept)
    b.table(
        [columns[j][0] for j in kept],
        [[row[j] for j in kept] for row in rows],
        widths_cm=[columns[j][1] * room for j in kept],
    )


def _years(n: int) -> str:
    return f"{n} an{'s' if n > 1 else ''}"


def _experience(who: LeaderRow) -> str:
    here = None if who.years_company is None else f"{_years(who.years_company)} dans l'entreprise"
    if who.years_total is None:
        return here or ""
    return _years(who.years_total) + (f", dont {here}" if here else "")


def _named(brand: str | None, model: str | None) -> str:
    return " ".join(x for x in (brand, model) if x)


def _added(data: FormData) -> int | None:
    """The people of the lines, added; None when that would not be the company's headcount."""
    counted = sum(s.count for s in data.staff)
    if not data.staff or data.company.team_doubtful:
        return None
    return counted if data.company.headcount in (None, counted) else None


def _headcount(b: DocBuilder, data: FormData) -> None:
    """The total the company gives once (ADR-107), asked when its lines are doubtful."""
    total = data.company.headcount
    if total is not None or data.company.team_doubtful:
        b.field("Effectif total de l'entreprise", people(total) if total else None, HEADCOUNT)


def staff_list(data: FormData) -> DocBuilder:
    b = _builder(data, "Moyens humains", data.title.value or "")
    b.note("Personnel déclaré dans votre profil Pilao.")
    if data.leaders:
        b.heading("Encadrement")
        _table(
            b,
            [("Rôle", 3), ("Nom", 3), ("Expérience", 3.5), ("Diplômes", 3.5), ("Chantiers", 4)],
            [
                [
                    r.role + (f" ({r.job_title})" if r.job_title else ""),
                    r.name or todo(f"nom, avec l'accord de la personne : {r.role.lower()}"),
                    _experience(r),
                    r.diplomas or "",
                    r.worksites or "",
                ]
                for r in data.leaders
            ],
        )
        b.heading("Équipe")
    if data.staff:
        total = _added(data)
        _table(
            b,
            [("Qualification", 5), ("Effectif", 2), ("Contrats", 3.5), ("Description", 6)],
            [
                *(
                    [s.qualification, str(s.count), s.status or "", s.description or ""]
                    for s in data.staff
                ),
                *([] if total is None else [["**Total**", f"**{total}**", "", ""]]),
            ],
        )
        if total is None:
            _headcount(b, data)
    else:
        b.paragraph(todo("personnel affecté au marché (Profil > Moyens humains)"))
    if data.trainings:
        b.heading("Formations du personnel")
        rows = [[name, str(n)] for name, n in data.trainings]
        b.table(["Formation, attestation à jour", "Personnes"], rows, widths_cm=(10, 3))
    b.heading("Certifications et qualifications")
    if data.certifications:
        b.table(
            ["Certification / qualification", "Numéro", "Valable jusqu'au"],
            [[n, num or "", french_date(u) or ""] for n, num, u in data.certifications],
            widths_cm=(8, 4, 4.5),
        )
    else:
        b.paragraph("Aucune certification déclarée dans votre profil.")
    return b


def equipment_list(data: FormData) -> DocBuilder:
    b = _builder(data, "Moyens matériels", data.title.value or "")
    b.note("Matériel déclaré dans votre profil Pilao.")
    if data.equipment:
        _table(
            b,
            [
                ("Matériel", 3.2), ("Catégorie", 2.7), ("Marque et modèle", 2.8), ("Nombre", 1.9),
                ("Bruit", 1.6), ("Dernière vérification", 2.5), ("Propriété", 2.3),
            ],
            [
                [
                    m.name,
                    m.category or "",
                    _named(m.brand, m.model),
                    "" if m.quantity is None else str(m.quantity),
                    "" if m.noise_db is None else f"{m.noise_db} dB(A)",
                    french_date(m.last_check_on) or "",
                    m.ownership or "",
                ]
                for m in data.equipment
            ],
        )  # fmt: skip
    else:
        b.paragraph(todo("matériel affecté au marché (Profil > Matériel)"))
    if data.products:
        b.heading("Produits")
        _table(
            b,
            [
                ("Produit", 4), ("Marque et référence", 3.5), ("Usage", 3.5),
                ("Norme ou label", 3.2), ("Fiche de sécurité du", 2.8),
            ],
            [
                [
                    p.name,
                    _named(p.brand, p.reference),
                    p.usage or "",
                    p.standard or "",
                    french_date(p.sheet_date) or "",
                ]
                for p in data.products
            ],
        )  # fmt: skip
    return b


def _site(r: ReferenceRow) -> str:
    """« Scolaire, 4 200 m² »."""
    surface = f"{r.surface_m2:,} m²".replace(",", " ") if r.surface_m2 else None
    return ", ".join(x for x in (r.sector, surface) if x)


def references_list(data: FormData) -> DocBuilder:
    b = _builder(data, "Liste des références", data.title.value or "")
    b.note(
        "Vos références (celles retenues pour le mémoire quand il existe), aucune n'est inventée."
    )
    if not data.references:
        b.paragraph(todo("références de prestations similaires (Profil > Références)"))
        return b
    _table(
        b,
        [
            ("Client", 3.1), ("Objet", 5.4), ("Lieu", 2.1), ("Année", 1.8), ("Contact", 2.6),
            ("Montant HT", 2.4),
        ],
        [
            [
                f"{r.client} ({'public' if r.public else 'privé'})",
                r.title
                + (f" — {r.duration_months} mois" if r.duration_months else "")
                + "".join(f". {said}" for said in (_site(r), r.description) if said),
                r.location or "",
                str(r.year) if r.year else "",
                r.contact or "",
                eur(r.amount_cents) or "",
            ]
            for r in data.references
        ],
    )  # fmt: skip
    return b


def planning(data: FormData) -> DocBuilder:
    b = _builder(data, "Trame de planning", data.title.value or "")
    b.note("Trame à adapter : seules les dates connues (DCE) sont remplies.")
    b.field(
        "Date limite de remise des offres", data.deadline.value, "date limite", data.deadline.source
    )
    b.field("Durée du marché", data.duration.value, "durée du marché", data.duration.source)
    rows = [
        [
            "Visite du site",
            data.site_visit.value or "Selon le règlement de la consultation",
            "Titulaire",
            "Prendre les mesures, repérer les contraintes d'accès et d'horaires",
        ],
        [
            "Remise de l'offre",
            data.deadline.value or todo("date limite"),
            "Titulaire",
            "Sur le profil acheteur indiqué au RC",
        ],
        ["Notification du marché", todo("date de notification"), "Acheteur", ""],
        [
            "Réunion de lancement",
            todo("date de la réunion de lancement"),
            "Acheteur et titulaire",
            "Interlocuteurs, plans, consignes de sécurité, accès",
        ],
    ]
    if CLEANING_TRADES & set(data.trades):
        rows.append(
            [
                "Reprise du personnel en place, le cas échéant",
                todo("date de reprise"),
                "Titulaire",
                "Convention collective de la propreté, annexe 7",
            ]
        )
    rows += [
        [
            "Formation des agents au site",
            todo("date de formation"),
            "Titulaire",
            "Protocoles, produits, sécurité",
        ],
        ["Démarrage des prestations", todo("date de démarrage"), "Titulaire", ""],
        [
            "Premier contrôle qualité contradictoire",
            todo("date du premier contrôle"),
            "Acheteur et titulaire",
            "",
        ],
        ["Bilans périodiques", todo("fréquence des bilans"), "Acheteur et titulaire", ""],
    ]
    b.table(
        ["Étape", "Échéance", "Responsable", "Observations"], rows, widths_cm=(4.5, 4, 3.3, 4.7)
    )
    return b


FORMS = {
    "dc1": ("DC1 — Lettre de candidature", dc1),
    "dc2": ("DC2 — Déclaration du candidat", dc2),
    "staff_list": ("Liste des moyens humains", staff_list),
    "equipment_list": ("Liste des moyens matériels", equipment_list),
    "references_list": ("Liste des références", references_list),
    "planning": ("Trame de planning", planning),
}


def is_turnover(line_key: str) -> bool:
    """A line of a document that asks the turnover: the company's own figure (ADR-099)."""
    return "chiffre d affaires" in line_key


def holds_amounts(kind: str, data: FormData, made: DocBuilder) -> bool:
    """The document says the turnover, or the amount of a reference."""
    if kind == "references_list":
        return any(r.amount_cents is not None for r in data.references)
    if kind != "dc2":
        return False
    said = any(line.value for key, line in made.lines.items() if is_turnover(key))
    return said or any(c is not None for c in (*data.revenues_cents, *data.activity_cents))
