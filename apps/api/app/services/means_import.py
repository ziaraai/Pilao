"""Excel template and import for the staff and equipment lists of the profile (US-1.3 CA1).

Many companies already keep these lists in a spreadsheet: they fill the template (or keep
their own headers, short forms are understood) and import it. A line already in the profile
(same qualification, same machine: case, accents and spacing aside) is skipped and reported,
so importing the same file twice doubles nothing.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel

from app.schemas.profile import CompanyProductIn, EquipmentIn, HumanResourceIn, PersonIn
from app.services.sheet_import import RowResult, Sheet, day, integer, norm, present, text


def _staff(values: dict[str, Any]) -> HumanResourceIn:
    return HumanResourceIn(
        **present(
            qualification=text(values.get("qualification")),
            count=integer(values.get("count"), "effectif"),
            status=text(values.get("status")),
            description=text(values.get("description")),
        )
    )


def _ownership(value: Any) -> str | None:
    key = norm(str(value or ""))
    if not key:
        return None
    if "propriete" in key or key in ("proprietaire", "achat", "achete", "achetee"):
        return "owned"
    if "locat" in key or key in ("loue", "louee"):
        return "rented"
    raise ValueError("propriété : « en propriété » ou « en location »")


def _equipment(values: dict[str, Any]) -> EquipmentIn:
    return EquipmentIn(
        **present(
            name=text(values.get("name")),
            category=text(values.get("category")),
            quantity=integer(values.get("quantity"), "quantité"),
            brand=text(values.get("brand")),
            model=text(values.get("model")),
            noise_db=integer(values.get("noise_db"), "bruit"),
            last_check_on=day(values.get("last_check_on"), "dernière vérification"),
            ownership=_ownership(values.get("ownership")),
        )
    )


def _product(values: dict[str, Any]) -> CompanyProductIn:
    return CompanyProductIn(
        **present(
            name=text(values.get("name")),
            brand=text(values.get("brand")),
            model=text(values.get("model")),
            usage=text(values.get("usage")),
            standard=text(values.get("standard")),
            sheet_date=day(values.get("sheet_date"), "date de la fiche"),
        )
    )


def _role(value: Any) -> str | None:
    key = norm(str(value or ""))
    for word, role in (
        ("suppl", "deputy"),
        ("adjoint", "deputy"),
        ("responsable", "site_manager"),
        ("chef d equipe", "team_leader"),
    ):
        if word in key:
            return role
    return "other" if key else None


def yes_or_no(value: Any, label: str) -> bool | None:
    key = norm(str(value or ""))
    if key in ("", "a demander"):
        return None
    if key in ("oui", "yes", "x", "ok"):
        return True
    if key in ("non", "no"):
        return False
    raise ValueError(f"{label} : « oui » ou « non »")


def _person(values: dict[str, Any]) -> PersonIn:
    return PersonIn(
        **present(
            role=_role(values.get("role")),
            name=text(values.get("name")),
            job_title=text(values.get("job_title")),
            years_total=integer(_years(values.get("years_total")), "expérience"),
            years_company=integer(_years(values.get("years_company")), "ancienneté"),
            diplomas=text(values.get("diplomas")),
            worksites=text(values.get("worksites")),
            agreed=yes_or_no(values.get("agreed"), "accord pour être nommé"),
        )
    )


def _years(value: Any) -> Any:
    """« 14 ans » is 14."""
    return re.sub(r"\s*ans?$", "", str(value or "").strip())


STAFF: Sheet[HumanResourceIn] = Sheet(
    title="Moyens humains",
    columns=(
        ("qualification", "Qualification", True),
        ("count", "Nombre", True),
        ("description", "Précisions", False),
        ("status", "Contrats", False),
    ),
    to_model=_staff,
    help_lines=(
        "Une ligne = une qualification et le nombre de personnes (ex. Agent de propreté, 12).",
        "Colonnes obligatoires : Qualification, Nombre.",
        "Contrats : par exemple « 8 CDI, 2 CDD » (facultatif).",
        "Précisions : formations, habilitations, ancienneté… (facultatif).",
        "Une qualification déjà présente dans votre profil n'est pas ajoutée une seconde fois.",
        "Ne modifiez pas la ligne d'en-tête. 500 lignes maximum par import.",
        "Seules les informations saisies ici seront utilisées dans vos mémoires.",
    ),
    aliases={
        "poste": "qualification",
        "fonction": "qualification",
        "effectif": "count",
        "nb": "count",
        "statut": "status",
        "contrat": "status",
        "type de contrat": "status",
        "description": "description",
        "commentaire": "description",
    },
)

EQUIPMENT: Sheet[EquipmentIn] = Sheet(
    title="Moyens matériels",
    columns=(
        ("name", "Matériel", True),
        ("category", "Type de matériel", False),
        ("quantity", "Quantité", False),
        ("brand", "Marque", False),
        ("model", "Modèle", False),
        ("noise_db", "Bruit (dB)", False),
        ("last_check_on", "Dernière vérification", False),
        ("ownership", "Propriété ou location", False),
    ),
    to_model=_equipment,
    help_lines=(
        "Une ligne = un matériel (ex. Autolaveuse Nilfisk SC450, autolaveuse, 4).",
        "Colonne obligatoire : Matériel (le nom ou le modèle de la machine).",
        (
            "Type de matériel : autolaveuse, monobrosse, aspirateur, nacelle… Il sert à"
            " regrouper votre matériel par type dans la liste des moyens matériels du dossier."
        ),
        "Quantité : un nombre entier (facultatif).",
        "Bruit : le niveau en décibels de la fiche technique, par exemple 66 (facultatif).",
        "Dernière vérification : une date, par exemple 04/05/2026 (facultatif).",
        "Propriété ou location : « en propriété » ou « en location » (facultatif).",
        "Un matériel déjà présent dans votre profil n'est pas ajouté une seconde fois.",
        "Ne modifiez pas la ligne d'en-tête. 500 lignes maximum par import.",
    ),
    aliases={
        "materiel": "name",
        "machine": "name",
        "designation": "name",
        "nom": "name",
        "categorie": "category",
        "type": "category",
        "qte": "quantity",
        "nombre": "quantity",
        "reference": "model",
        "bruit": "noise_db",
        "bruit db a": "noise_db",
        "niveau sonore": "noise_db",
        "derniere verification": "last_check_on",
        "date de verification": "last_check_on",
        "verification": "last_check_on",
        "propriete": "ownership",
        "location": "ownership",
    },
)


PRODUCTS: Sheet[CompanyProductIn] = Sheet(
    title="Produits d'entretien",
    columns=(
        ("name", "Produit", True),
        ("brand", "Marque", False),
        ("model", "Référence", False),
        ("usage", "Usage", False),
        ("standard", "Norme ou label", False),
        ("sheet_date", "Date de la fiche de sécurité", False),
    ),
    to_model=_product,
    help_lines=(
        "Une ligne = un produit (ex. Sani Plus, Hydrachim, 420103, sanitaires, EN 14476).",
        "Colonne obligatoire : Produit.",
        "Date de la fiche de sécurité : la dernière révision, par exemple 04/05/2026 (facultatif).",
        "La fiche de sécurité elle-même se joint au produit, dans votre profil.",
        "Un produit déjà présent dans votre profil n'est pas ajouté une seconde fois.",
        "Ne modifiez pas la ligne d'en-tête. 500 lignes maximum par import.",
    ),
    aliases={
        "designation": "name",
        "nom": "name",
        "nom du produit": "name",
        "fabricant": "brand",
        "ref": "model",
        "utilisation": "usage",
        "norme": "standard",
        "label": "standard",
        "date de la fiche": "sheet_date",
        "date fds": "sheet_date",
    },
)

PEOPLE: Sheet[PersonIn] = Sheet(
    title="Encadrement",
    columns=(
        ("role", "Rôle", True),
        ("name", "Nom et prénom", True),
        ("job_title", "Poste", False),
        ("years_total", "Années d'expérience", False),
        ("years_company", "Dont chez nous", False),
        ("diplomas", "Diplômes et formations", False),
        ("worksites", "Chantiers suivis", False),
        ("agreed", "Accord pour être nommé (oui / non)", False),
    ),
    to_model=_person,
    help_lines=(
        "Une ligne = une personne qui encadre les chantiers.",
        "Colonnes obligatoires : Rôle, Nom et prénom.",
        "Rôle : responsable de chantier, suppléant, chef d'équipe ou autre.",
        (
            "Accord : « oui » si la personne accepte d'être nommée dans vos offres. Sans accord,"
            " son expérience est citée, jamais son nom."
        ),
        "Ni adresse, ni date de naissance, ni téléphone : un acheteur n'en a pas besoin.",
        "Une personne déjà présente dans votre profil n'est pas ajoutée une seconde fois.",
        "Ne modifiez pas la ligne d'en-tête. 500 lignes maximum par import.",
    ),
    aliases={
        "fonction": "role",
        "nom": "name",
        "nom prenom": "name",
        "personne": "name",
        "metier": "job_title",
        "experience": "years_total",
        "anciennete": "years_company",
        "diplomes": "diplomas",
        "formations": "diplomas",
        "chantiers": "worksites",
        "accord": "agreed",
    },
)


@dataclass
class Sorted:
    """The rows of an import, once checked against the profile and against each other."""

    new: list[RowResult[Any]]
    skipped: list[RowResult[Any]]  # ``error`` holds the reason, shown as a note
    errors: list[RowResult[Any]]


def sort_rows[M: BaseModel](
    rows: list[RowResult[M]], existing: Sequence[str], name_field: str
) -> Sorted:
    """Split the parsed rows into lines to add, duplicates to skip and lines in error."""
    known = {norm(name): name for name in existing}
    seen: set[str] = set()
    out = Sorted(new=[], skipped=[], errors=[])
    for r in rows:
        if r.data is None:
            out.errors.append(r)
            continue
        name = str(getattr(r.data, name_field))
        key = norm(name)
        if key in known:
            out.skipped.append(RowResult(r.row, error=f"déjà dans votre profil : « {known[key]} »"))
        elif key in seen:
            out.skipped.append(
                RowResult(r.row, error=f"déjà plus haut dans le fichier : « {name} »")
            )
        else:
            seen.add(key)
            out.new.append(r)
    return out
