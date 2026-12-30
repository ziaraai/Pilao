"""The lines a pre-filled document asks the company for (ADR-078): what each one means, how to
write it, and where the profile keeps it, so an answer can serve every dossier."""

import re
from dataclasses import dataclass
from decimal import Decimal

from app.domain.memoir_checks import marker_key

LEGAL_FORM = "forme juridique"
ADDRESS = "adresse du siège social"
NAF = "code NAF"
PHONE = "téléphone (Profil > Identité)"
EMAIL = "adresse électronique (Profil > Identité)"
SIGNATORY = "personne habilitée à engager l'entreprise"
# asked by the buyer's act (ADR-098)
CAPITAL = "capital social"
REGISTRY = "inscription au registre du commerce (RCS)"
ROLE = "qualité du signataire"
LAST_NAME = "nom de famille du signataire"
FIRST_NAME = "prénom du signataire"
AMOUNT = "montant HT de l'offre"
STAFF = "effectif affecté (Profil > Moyens humains)"
HEADCOUNT = "effectif total de l'entreprise"
VAT_RATE = "taux de TVA"


@dataclass(frozen=True)
class Hint:
    help: str
    example: str | None = None


def _activity(year: int) -> str:
    return f"part du {_revenue(year)} pour ce type de prestations"


def _revenue(year: int) -> str:
    return f"chiffre d'affaires N-{year}"


_WHEN = {1: "de la dernière année close", 2: "de l'avant-dernière année", 3: "d'il y a trois ans"}
_HINTS: dict[str, Hint] = {
    "nom de l'acheteur": Hint(
        "La mairie, l'hôpital ou l'organisme qui passe le marché. C'est écrit en première page du "
        "règlement de la consultation (RC).",
        "ex. Ville de Montbrison",
    ),
    "référence donnée par l'acheteur": Hint(
        "Le numéro de la consultation, sur l'annonce et en première page du RC.", "ex. 2026-NET-04"
    ),
    "lot(s) visé(s), le cas échéant": Hint(
        "Le ou les lots auxquels vous répondez. Un marché sans lot : « Sans objet ».",
        "ex. Lot 2 : vitrerie",
    ),
    "candidature pour tout le marché ou pour des lots (case à cocher)": Hint(
        "Dites si vous répondez à tout le marché ou seulement à certains lots."
    ),
    "candidat seul ou groupement (case à cocher)": Hint(
        "Seul : votre entreprise répond en son nom. En groupement : vous répondez avec une ou "
        "plusieurs autres entreprises, et vous signez ensemble."
    ),
    "groupement conjoint ou solidaire (case à cocher)": Hint(
        "Conjoint : chacun répond de sa part. Solidaire : chacun répond de tout le marché. Le RC "
        "impose parfois l'un des deux."
    ),
    "redressement judiciaire, oui ou non (case à cocher)": Hint(
        "Dites si le tribunal a ouvert un redressement judiciaire pour votre entreprise. Oui : "
        "joignez la copie du jugement."
    ),
    "sous-traitance envisagée ou non (case à cocher)": Hint(
        "Dites si une autre entreprise fera une partie du travail à votre place. Oui : il faut un "
        "DC4 par sous-traitant."
    ),
    LEGAL_FORM: Hint("Le statut de votre société, écrit sur votre Kbis.", "ex. SARL"),
    ADDRESS: Hint("L'adresse écrite sur votre Kbis.", "ex. 12 rue de la Paix, 69001 Lyon"),
    NAF: Hint(
        "Le code d'activité donné par l'INSEE, sur votre avis de situation SIRENE.", "ex. 81.21Z"
    ),
    "TVA": Hint("Votre numéro de TVA intracommunautaire.", "ex. FR12 345678901"),
    PHONE: Hint("Le numéro où l'acheteur peut vous joindre.", "ex. 04 78 00 00 00"),
    EMAIL: Hint(
        "L'adresse où l'acheteur vous écrira : questions, notification du marché.",
        "ex. contact@monentreprise.fr",
    ),
    SIGNATORY: Hint(
        "La personne qui signe l'offre : le gérant, le président, ou quelqu'un qui a reçu un "
        "pouvoir. Donnez son nom et sa qualité.",
        "ex. Karim Martin, gérant",
    ),
    CAPITAL: Hint("Le capital de votre société, écrit sur votre Kbis.", "ex. 10 000 €"),
    REGISTRY: Hint(
        "La ville du greffe et votre numéro, en haut de votre Kbis.", "ex. RCS Lyon 123 456 789"
    ),
    ROLE: Hint("Ce que la personne qui signe est dans l'entreprise.", "ex. gérant"),
    LAST_NAME: Hint("Le nom de famille, seul, de la personne qui signe.", "ex. Martin"),
    FIRST_NAME: Hint("Le prénom de la personne qui signe.", "ex. Karim"),
    AMOUNT: Hint(
        "Le total hors taxes de votre fichier de prix. Remplissez l'étape Prix : il s'écrira ici "
        "tout seul.",
        "ex. 48 250,00 €",
    ),
    VAT_RATE: Hint("Le taux de TVA de vos prestations.", "ex. 20 %"),
    "lieu et date de signature": Hint(
        "La ville et le jour où vous signerez. Vous signez vous-même, sur le document final.",
        "ex. Lyon, le 5 janvier 2027",
    ),
    STAFF: Hint(
        "Le nombre de personnes de votre entreprise pour ce type de travail.",
        "ex. 12 agents et 2 chefs d'équipe",
    ),
    HEADCOUNT: Hint(
        "Combien de personnes votre entreprise emploie en tout, chacune comptée une seule fois.",
        "ex. 14 salariés",
    ),
    "effectif": Hint("Le nombre de salariés de votre entreprise.", "ex. 14 salariés"),
    "moyens matériels (Profil > Matériel)": Hint(
        "Vos machines et véhicules pour ce marché.", "ex. 3 autolaveuses, 2 monobrosses, 1 camion"
    ),
    "références de prestations similaires (Profil > Références)": Hint(
        "Des clients pour qui vous avez déjà fait ce travail, ces trois dernières années.",
        "ex. Ville de Montbrison, nettoyage des écoles, 2022-2025, 85 000 € HT par an",
    ),
    "attestations à jour (coffre-fort)": Hint(
        "Vos attestations URSSAF, fiscale, d'assurance : déposez-les dans le coffre-fort, elles "
        "s'inscrivent ici et partent dans le ZIP."
    ),
    "personnel affecté au marché (Profil > Moyens humains)": Hint(
        "Qui travaillera sur ce marché : combien de personnes, et leur métier.",
        "ex. 4 agents de propreté, 1 chef d'équipe",
    ),
    "matériel affecté au marché (Profil > Matériel)": Hint(
        "Les machines et le matériel que vous utiliserez sur ce marché.",
        "ex. 1 autolaveuse, 2 chariots de ménage, 1 monobrosse",
    ),
    "date limite": Hint("Le jour et l'heure limites pour déposer l'offre, écrits dans le RC."),
    "durée du marché": Hint(
        "Combien de temps dure le marché : voir le RC ou le CCAP.", "ex. 3 ans"
    ),
    "date de notification": Hint(
        "Le jour où l'acheteur vous annonce que vous avez gagné. Vous pouvez mettre une date "
        "prévue, ou « à la décision de l'acheteur ».",
        "ex. mars 2027 (prévue)",
    ),
    "date de la réunion de lancement": Hint(
        "La première réunion avec l'acheteur, après la notification.",
        "ex. dans la semaine qui suit la notification",
    ),
    "date de reprise": Hint(
        "Le jour où vous reprenez les agents déjà en place (annexe 7 de la convention de la "
        "propreté) : c'est en général le premier jour du marché.",
        "ex. au démarrage du marché",
    ),
    "date de formation": Hint(
        "Quand vos agents découvrent le site et les consignes, avant de commencer.",
        "ex. la semaine avant le démarrage",
    ),
    "date de démarrage": Hint(
        "Le premier jour de travail : le CCAP ou l'acte d'engagement le donne souvent.",
        "ex. 1er avril 2027",
    ),
    "date du premier contrôle": Hint(
        "La première visite de contrôle avec l'acheteur.", "ex. un mois après le démarrage"
    ),
    "fréquence des bilans": Hint(
        "Tous les combien vous faites le point avec l'acheteur.", "ex. tous les trois mois"
    ),
    **{
        _revenue(n): Hint(
            f"Le chiffre d'affaires hors taxes {_WHEN[n]} : il est dans votre bilan.",
            "ex. 850 000 €",
        )
        for n in _WHEN
    },
    **{
        _activity(n): Hint(
            f"Dans le chiffre d'affaires {_WHEN[n]}, la part faite avec ce métier (le nettoyage, "
            "par exemple), en euros ou en pourcentage. Votre comptable peut vous la donner.",
            "ex. 765 000 €",
        )
        for n in _WHEN
    },
}
_BY_KEY = {marker_key(text): hint for text, hint in _HINTS.items()}


def hint(key: str) -> Hint | None:
    return _BY_KEY.get(key)


# ---------- an answer that serves every dossier ---------------------------------------------

_KEPT = {
    marker_key(text): field
    for text, field in (
        (LEGAL_FORM, "legal_form"),
        (ADDRESS, "address"),
        (NAF, "naf_code"),
        (PHONE, "phone"),
        (EMAIL, "contact_email"),
        (SIGNATORY, "signatory"),
        (ROLE, "signatory_role"),
        (CAPITAL, "capital"),
        (REGISTRY, "registry"),
        (HEADCOUNT, "headcount"),
        *((_revenue(n), f"revenue_y{n}_cents") for n in _WHEN),
        *((_activity(n), f"activity_y{n}_cents") for n in _WHEN),
    )
}
_ADDRESS = re.compile(r"^(?P<line>.+?)[\s,;–-]+(?P<code>\d{5})[\s,]+(?P<city>\D.*)$", re.DOTALL)
_NAF = re.compile(r"^(\d{2})\.?(\d{2})\s*([A-Za-z])$")
_AMOUNT = re.compile(
    r"^(?P<digits>\d[\d\s.,]*?)\s*(?P<unit>k|m|mille|millions?)?\s*(?:€|(?:d['’])?euros?)?\s*(?:ht)?\.?$",
    re.IGNORECASE,
)


def goes_to_profile(key: str) -> bool:
    return key in _KEPT


def euro_cents(text: str) -> int | None:
    """« 850 000 € », « 1,2 M€ », « 850.000 »: an amount, in cents; None when unsure."""
    found = _AMOUNT.match(" ".join(text.split()))
    if found is None:
        return None
    digits = re.sub(r"\s", "", found["digits"])
    if re.fullmatch(r"\d{1,3}(?:[.,]\d{3})+", digits):
        digits = re.sub(r"[.,]", "", digits)  # « 850.000 »: thousands
    digits = digits.replace(",", ".")
    if digits.count(".") > 1 or digits.endswith("."):
        return None
    unit = (found["unit"] or "").lower()
    times = 1000 if unit in ("k", "mille") else 1_000_000 if unit.startswith("m") else 1
    return int((Decimal(digits) * times * 100).quantize(Decimal(1)))


def rate_bp(text: str) -> int | None:
    """« 20 % », « 5,5 » → 2000, 550; None when it is not a rate."""
    found = re.fullmatch(r"\s*(\d{1,2}(?:[.,]\d{1,2})?)\s*%?\s*", text)
    return int(Decimal(found[1].replace(",", ".")) * 100) if found else None


_PEOPLE = re.compile(
    r"(\d{1,3}(?:\s\d{3})+|\d{1,6})\s*(?:salariés?|personnes?|agents?)?\.?", re.IGNORECASE
)


def people_count(text: str) -> int | None:
    """« 13 salariés », « 1 200 » → 13, 1200; None when it is not a number of people."""
    found = _PEOPLE.fullmatch(" ".join(text.split()))
    return int(re.sub(r"\s", "", found[1])) if found else None


def profile_change(key: str, answer: str) -> dict[str, str | int] | None:
    """What an answer changes in the company's profile; None when it is not a line of the
    profile, or not written in a way that can be filed there."""
    field, text = _KEPT.get(key), " ".join(answer.split())
    if field is None or not text:
        return None
    if field == "address":
        found = _ADDRESS.match(text)
        if found is None:
            return None
        return {
            "address_line": found["line"].strip(" ,"),
            "postal_code": found["code"],
            "city": found["city"].strip(" ,"),
        }
    if field == "signatory":
        name, _, role = (part.strip() for part in text.partition(","))
        signatory: dict[str, str | int] = {"signatory_name": name}
        return signatory | ({"signatory_role": role} if role else {})
    if field == "naf_code":
        naf = _NAF.match(text)
        return {field: f"{naf[1]}.{naf[2]}{naf[3].upper()}"} if naf else None
    if field == "headcount":
        count = people_count(text)
        return None if count is None else {field: count}
    if field.startswith(("revenue_", "activity_")):
        cents = euro_cents(text)
        return None if cents is None else {field: cents}
    return {field: text}
