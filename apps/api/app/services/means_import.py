"""Excel template and import for the staff and equipment lists of the profile (US-1.3 CA1).

Many companies already keep these lists in a spreadsheet: they fill the template (or keep
their own headers, short forms are understood) and import it. A line already in the profile
(same qualification, same machine: case, accents and spacing aside) is skipped and reported,
so importing the same file twice doubles nothing.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel

from app.schemas.profile import EquipmentIn, HumanResourceIn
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
