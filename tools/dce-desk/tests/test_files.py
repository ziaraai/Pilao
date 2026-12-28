"""Names and contents of the files taken: what Windows accepts, what the file really is."""

import io
import zipfile
from pathlib import Path

import pytest

from pilao_dce.files import (
    folder_name,
    free_path,
    is_web_page,
    real_name,
    safe_name,
    told_name,
)


def zipped(*names: str) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        for name in names:
            z.writestr(name, b"x")
    return out.getvalue()


@pytest.fixture
def keep(tmp_path: Path):  # type: ignore[no-untyped-def]
    def write(data: bytes) -> Path:
        path = tmp_path / "download"
        path.write_bytes(data)
        return path

    return write


def test_a_folder_says_the_deadline_the_buyer_and_the_subject() -> None:
    name = folder_name("2027-01-22T11:00:00Z", "SDIS de l'Allier", "Nettoyage des locaux")
    assert name == "2027-01-22 SDIS de l'Allier - Nettoyage des locaux"
    assert folder_name(None, None, "Vitres") == "Sans date - Vitres"


def test_a_folder_is_one_windows_accepts() -> None:
    name = folder_name("2027-01-22T11:00:00Z", 'Ville: "X/Y"', "Lot 1 | a\\b <c>? *\n suite.")
    assert name == "2027-01-22 Ville X Y - Lot 1 a b c suite"
    assert len(folder_name("2027-01-22T11:00:00Z", "B" * 90, "T" * 400)) <= 110
    assert not folder_name(None, None, "Fin. . ").endswith((".", " "))


@pytest.mark.parametrize(
    ("given", "expected"),
    [
        ("RC.pdf", "RC.pdf"),
        ("../../etc/passwd", "passwd"),
        ("C:\\temp\\CCTP.docx", "CCTP.docx"),
        ("a:b?.pdf", "a b.pdf"),
        ("CON.pdf", "_CON.pdf"),
        ("", "fichier"),
        ("...", "fichier"),
    ],
)
def test_a_file_name_stays_in_its_folder(given: str, expected: str) -> None:
    assert safe_name(given) == expected


def test_a_long_name_keeps_its_extension() -> None:
    name = safe_name("N" * 300 + ".pdf")
    assert len(name) <= 120 and name.endswith(".pdf")


def test_a_missing_extension_is_read_in_the_file(keep) -> None:  # type: ignore[no-untyped-def]
    assert real_name("unknown", keep(b"%PDF-1.7 x")) == "unknown.pdf"
    assert real_name("index.cfm", keep(zipped("RC.pdf"))) == "index.zip"
    assert (
        real_name("CCTP", keep(zipped("[Content_Types].xml", "word/document.xml"))) == "CCTP.docx"
    )
    assert real_name("BPU", keep(zipped("xl/workbook.xml"))) == "BPU.xlsx"
    assert real_name("Plan", keep(b"AC1032 x")) == "Plan.dwg"
    assert real_name("AE", keep(b"{\\rtf1 x")) == "AE.rtf"
    assert real_name("Lot 1.2 plans", keep(b"%PDF-1.7 x")) == "Lot 1.2 plans.pdf"


def test_a_right_name_is_not_touched(keep) -> None:  # type: ignore[no-untyped-def]
    assert real_name("RC.PDF", keep(b"%PDF-1.7 x")) == "RC.PDF"
    assert real_name("BPU.xls", keep(b"\xd0\xcf\x11\xe0 x")) == "BPU.xls"
    assert real_name("mystere", keep(b"\x00\x01")) == "mystere"


def test_an_error_page_is_not_a_file_of_the_dce(keep) -> None:  # type: ignore[no-untyped-def]
    assert is_web_page("RC.pdf", keep(b"\r\n <!DOCTYPE html><html><body>Session expir"))
    assert is_web_page("unknown", keep(b"\xef\xbb\xbf<HTML>"))
    assert not is_web_page("RC.pdf", keep(b"%PDF-1.7"))
    assert not is_web_page("annexe.html", keep(b"<html>"))


def test_two_files_of_the_same_name_are_both_kept(tmp_path: Path) -> None:
    assert free_path(tmp_path, "RC.pdf") == tmp_path / "RC.pdf"
    (tmp_path / "RC.pdf").touch()
    assert free_path(tmp_path, "RC.pdf") == tmp_path / "RC (2).pdf"
    (tmp_path / "RC (2).pdf").touch()
    assert free_path(tmp_path, "RC.pdf") == tmp_path / "RC (3).pdf"


def test_a_file_without_a_name_takes_the_one_of_the_page() -> None:
    assert told_name("unknown", "CCTP lot 1") == "CCTP lot 1"
    assert told_name("index.cfm", "Annexe 2.xlsx") == "Annexe 2.xlsx"
    assert told_name("unknown", "CCTP lot 1 (1,2 Mo) 12/12/2026") == "CCTP lot 1"
    assert told_name("RC.pdf", "Règlement") == "RC.pdf"
    assert told_name("26F12.pdf", "Télécharger") == "26F12.pdf"
    assert told_name("unknown", "") == "unknown"
