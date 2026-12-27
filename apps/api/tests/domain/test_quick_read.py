"""What Pilao keeps of a plate, a safety sheet or a CV it reads (ADR-101): only what is written,
never what a buyer has no need of."""

from datetime import date
from typing import Any

import pytest

from app.domain import quick_read as qr

TODAY = date(2026, 12, 27)
SHEET = """FICHE DE DONNÉES DE SÉCURITÉ (règlement CE 1907/2006)
Nom du produit : SANI PLUS détergent désinfectant   Réf. 420103
Fournisseur : Hydrachim, 35370 Le Pertre
Utilisation : nettoyage et désinfection des sanitaires
Norme : EN 14476
Version 4 - Date de révision : 12/03/2025"""
MACHINE = """Autolaveuse autotractée Nilfisk SC351
Niveau de pression acoustique 65,4 dB(A)
Largeur de travail 370 mm"""
CV = """Ana SILVA
12 rue des Lilas, 69003 Lyon - 06 12 34 56 78 - ana.silva@exemple.fr
Née le 04/05/1985
Responsable de secteur
2019 - aujourd'hui : ENG PRO, responsable de secteur, écoles de Lyon 3e
2012 - 2019 : Propreté Services, chef d'équipe, hôpital de Vienne
CQP chef d'équipe (2014), SST"""


def _read(kind: str, text: str | None, company: str = "ENG PRO", **data: Any) -> qr.Found:
    read = qr.SheetRead.model_validate({"kind": kind, **data})
    asked = "person" if kind == "other" else kind
    return qr.checked(read, asked, text, company, TODAY)  # type: ignore[arg-type]


def _notes(found: qr.Found) -> dict[str, str]:
    return {n.on: n.text for n in found.notes}


# ---------- a product --------------------------------------------------------------------------


def _product(text: str | None = SHEET, **over: Any) -> qr.Found:
    data = {
        "name": "Détergent désinfectant Sani Plus",
        "brand": "Hydrachim",
        "model": "420103",
        "usage": "Sanitaires",
        "standard": "EN 14476",
        "sheet_date": "2025-03-12",
    }
    return _read("product", text, **data | over)


def test_a_safety_sheet_fills_the_product() -> None:
    found = _product()
    assert found.values == {
        "name": "Détergent désinfectant Sani Plus",
        "brand": "Hydrachim",
        "model": "420103",
        "usage": "Sanitaires",
        "standard": "EN 14476",
        "sheet_date": date(2025, 3, 12),
    }
    assert found.notes == []


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("brand", "Tork"),
        ("model", "999888"),
        ("standard", "EN 1276"),
        ("sheet_date", "2024-01-01"),
        ("sheet_date", "2030-01-01"),
        ("sheet_date", "un jour"),
    ],
)
def test_what_the_sheet_does_not_say_is_dropped(field: str, value: str) -> None:
    assert field not in _product(**{field: value}).values


def test_a_name_pilao_deduced_is_to_check() -> None:
    found = _product(name="Nettoyant vitres")
    assert found.values["name"] == "Nettoyant vitres"
    assert "à vérifier" in _notes(found)["name"]


def test_a_photo_is_to_check_as_a_whole() -> None:
    found = _product(text=None)
    assert found.values["brand"] == "Hydrachim"
    assert _notes(found) == {"file": qr.CHECK_PHOTO}


# ---------- a machine --------------------------------------------------------------------------


def test_a_plate_fills_the_machine_and_its_noise_is_rounded_up() -> None:
    found = _read(
        "equipment",
        MACHINE,
        name="Autolaveuse autotractée",
        category="autolaveuse",
        brand="Nilfisk",
        model="SC351",
        noise_db="65,4 dB(A)",
    )
    assert found.values == {
        "name": "Autolaveuse autotractée",
        "category": "autolaveuse",
        "brand": "Nilfisk",
        "model": "SC351",
        "noise_db": 66,
    }


@pytest.mark.parametrize("noise", ["70", "650", "fort", "", None])
def test_a_noise_that_is_not_written_or_not_one_is_dropped(noise: str | None) -> None:
    found = _read("equipment", MACHINE, name="Autolaveuse", noise_db=noise)
    assert "noise_db" not in found.values


def test_another_document_is_told() -> None:
    read = qr.SheetRead.model_validate({"kind": "equipment", "name": "Autolaveuse"})
    found = qr.checked(read, "product", MACHINE, "ENG PRO", TODAY)
    assert _notes(found)["file"] == "Ce fichier parle plutôt d'une machine : vérifiez tout."


def test_nothing_read_is_told() -> None:
    found = _read("other", "Menu de la cantine")
    assert found.values == {}
    assert _notes(found)["file"] == qr.NOTHING


# ---------- a person ---------------------------------------------------------------------------


def _person(text: str | None = CV, **over: Any) -> qr.Found:
    data = {
        "name": "Ana Silva",
        "job_title": "Responsable de secteur",
        "first_year": 2012,
        "company_year": 2019,
        "diplomas": ["CQP chef d'équipe", "SST"],
        "worksites": ["Écoles de Lyon 3e", "Hôpital de Vienne"],
    }
    return _read("person", text, **data | over)


def test_a_cv_gives_what_a_buyer_asks() -> None:
    found = _person()
    assert found.values == {
        "name": "Ana Silva",
        "job_title": "Responsable de secteur",
        "years_total": 14,
        "years_company": 7,
        "diplomas": "CQP chef d'équipe, SST",
        "worksites": "Écoles de Lyon 3e ; Hôpital de Vienne",
    }
    notes = _notes(found)
    assert "2012" in notes["years_total"] and "à vérifier" in notes["years_total"]
    assert "2019" in notes["years_company"]


def test_the_experience_the_cv_says_wins_over_the_sum() -> None:
    found = _person(CV + "\n15 ans d'expérience", experience_years=15)
    assert found.values["years_total"] == 15
    assert "years_total" not in _notes(found)


def test_our_name_is_found_without_its_legal_form() -> None:
    assert _person(company="SARL Eng Pro").values["years_company"] == 7
    services = CV.replace("ENG PRO", "Propreté Services")
    assert _person(services, company="Propreté Services SAS").values["years_company"] == 7


def test_years_in_a_company_that_is_not_ours_are_not_counted() -> None:
    assert "years_company" not in _person(company="Autre Société").values


def test_years_that_do_not_hold_are_dropped() -> None:
    assert "years_total" not in _person(first_year=1998).values  # not in the CV
    assert "years_total" not in _person(CV + " 2031", first_year=2031, company_year=None).values
    late = _person(first_year=2019, company_year=2012)
    assert "years_company" not in late.values  # longer here than at work


def test_a_cv_that_shows_private_details_is_told_and_they_are_never_kept() -> None:
    found = _person(
        diplomas=["SST", "née le 04/05/1985", "ana.silva@exemple.fr"],
        worksites=["Écoles de Lyon 3e, 06 12 34 56 78", "12 rue des Lilas, 69003 Lyon"],
    )
    assert found.values["diplomas"] == "SST"
    assert "worksites" not in found.values
    assert _notes(found)["cv_file_id"] == qr.PRIVATE


def test_a_clean_cv_has_no_warning() -> None:
    clean = "Ana SILVA\nResponsable de secteur\n2012 : chef d'équipe, hôpital de Vienne"
    assert "cv_file_id" not in _notes(_person(clean, diplomas=[], worksites=[]))
    photo = _person(None, shows_private=True)
    assert _notes(photo)["cv_file_id"] == qr.PRIVATE


def test_a_model_that_answers_badly_breaks_nothing() -> None:
    read = qr.SheetRead.model_validate(
        {"kind": None, "name": 12, "diplomas": "SST", "worksites": None, "first_year": "2012"}
    )
    assert (read.kind, read.name, read.diplomas, read.worksites) == ("other", "12", ["SST"], [])
    assert read.first_year == 2012


# ---------- the line that is already there ------------------------------------------------------


def _known(id_: str, name: str, brand: str | None = None, model: str | None = None) -> qr.Known:
    return qr.Known(id_, name, brand, model)


@pytest.mark.parametrize(
    ("line", "same"),
    [
        (_known("a", "Autolaveuse", "Nilfisk", "SC 351"), True),
        (_known("a", "Autolaveuse Nilfisk SC351"), True),
        (_known("a", "Machine du dépôt", None, "sc351"), True),
        (_known("a", "Autolaveuse", "Karcher", "SC351"), False),
        (_known("a", "Autolaveuse", "Nilfisk", "SC450"), False),
        (_known("a", "Autolaveuse Nilfisk SC3510"), False),
        (_known("a", "autolaveuses"), True),
        (_known("a", "Monobrosse"), False),
    ],
)
def test_a_machine_already_there_is_found(line: qr.Known, same: bool) -> None:
    values = {"name": "Autolaveuse", "brand": "Nilfisk", "model": "SC351"}
    assert qr.same_line("equipment", values, [line]) == ("a" if same else None)


def test_the_model_wins_over_the_name() -> None:
    lines = [_known("a", "Autolaveuse"), _known("b", "Grande laveuse", "Nilfisk", "SC351")]
    values = {"name": "Autolaveuse", "brand": "Nilfisk", "model": "SC351"}
    assert qr.same_line("equipment", values, lines) == "b"


def test_a_person_is_found_whatever_the_order_of_the_names() -> None:
    lines = [_known("a", "Paul Girard"), _known("b", "SILVA Ana")]
    assert qr.same_line("person", {"name": "Ana Silva"}, lines) == "b"
    assert qr.same_line("person", {"name": "Ana Costa"}, lines) is None
    assert qr.same_line("person", {}, lines) is None


# ---------- completing it -----------------------------------------------------------------------


def test_a_line_is_completed_never_overwritten() -> None:
    before = {"name": "Machine du dépôt", "brand": "Nilfisk", "model": None, "noise_db": 68}
    values, notes = qr.completed(
        before,
        {"name": "Autolaveuse", "brand": "NILFISK", "model": "SC351", "noise_db": 66},
    )
    assert values == {
        "name": "Machine du dépôt",
        "brand": "Nilfisk",
        "model": "SC351",
        "noise_db": 68,
    }
    assert [(n.on, n.text) for n in notes] == [("noise_db", "Le fichier dit : 66.")]


def test_what_a_completed_line_took_from_the_file_is_still_to_check() -> None:
    told = [
        qr.Note("file", qr.CHECK_PHOTO),
        qr.Note("years_total", "Compté depuis 2014"),
        qr.Note("cv_file_id", qr.PRIVATE),
        qr.Note("job_title", "déduit"),
    ]
    _, notes = qr.completed(
        {"name": "Ana Silva", "years_total": None, "job_title": "Chef d'équipe"},
        {"name": "Ana Silva", "years_total": 12, "job_title": "Chef d'équipe"},
        told,
    )
    assert [n.on for n in notes] == ["file", "years_total", "cv_file_id"]


def test_a_new_sheet_brings_its_date() -> None:
    values, notes = qr.completed(
        {"name": "Sani Plus", "sheet_date": date(2022, 1, 1)},
        {"name": "Sani Plus", "sheet_date": date(2025, 3, 12)},
    )
    assert values["sheet_date"] == date(2025, 3, 12)
    assert notes == []
