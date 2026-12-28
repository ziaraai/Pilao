"""What was taken, in the words of a DCE: the person sees at once what is not there."""

import io
import zipfile
from pathlib import Path

import pytest

from pilao_dce.pieces import absent, described, inside, named, whole


def zipped(**files: bytes) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in files.items():
            z.writestr(name, data)
    return out.getvalue()


@pytest.mark.parametrize(
    ("name", "piece"),
    [
        ("RC.pdf", "RC"),
        ("2026-12_Reglement_de_consultation.pdf", "RC"),
        ("Règlement de la consultation VF.docx", "RC"),
        ("Lettre de consultation.pdf", "RC"),
        ("CCTP lot 1.pdf", "CCTP"),
        ("26F12_CCTPlot1.pdf", "CCTP"),
        ("CCP nettoyage.pdf", "CCTP"),
        ("Cahier des charges.pdf", "CCTP"),
        ("Cahier des Clauses Techniques Particulières.pdf", "CCTP"),
        ("CCAP.pdf", "CCAP"),
        ("Acte d'engagement.docx", "AE"),
        ("ATTRI1.pdf", "AE"),
        ("BPU-DQE.xlsx", "prix"),
        ("DPGF lot 2.xls", "prix"),
        ("Annexe 2 au CCTP - liste des locaux.pdf", None),
        ("Plan RDC.pdf", None),
        ("unknown.pdf", None),
    ],
)
def test_the_name_of_a_file_says_the_piece(name: str, piece: str | None) -> None:
    assert named([name]) == ([piece] if piece else [])


def test_pieces_are_said_once_in_the_order_of_a_dce() -> None:
    names = ["bpu.xlsx", "CCTP lot 2.pdf", "CCTP lot 1.pdf", "RC.pdf"]
    assert named(names) == ["RC", "CCTP", "prix"]


def test_a_zip_is_opened_and_the_one_inside_it_too(tmp_path: Path) -> None:
    path = tmp_path / "DCE.zip"
    deep = zipped(**{"Lot 1/CCTP.pdf": b"x"})
    path.write_bytes(zipped(**{"Pièces/RC.pdf": b"x", "Lot 1.zip": deep, "Lot 2.zip": b"no zip"}))
    assert named(inside(path)) == ["RC", "CCTP"]
    alone = tmp_path / "RC.pdf"
    alone.write_bytes(b"%PDF")
    assert inside(alone) == ["RC.pdf"]


def test_a_zip_cut_on_its_way_is_not_whole(tmp_path: Path) -> None:
    path = tmp_path / "DCE.zip"
    data = zipped(**{"RC.pdf": b"rc" * 5000, "CCTP.pdf": bytes(range(256)) * 50})
    path.write_bytes(data)
    assert whole(path)
    path.write_bytes(data[: len(data) // 2])
    assert not whole(path)
    broken = bytearray(data)
    broken[60] ^= 0xFF  # the end is there, a file inside is damaged
    path.write_bytes(bytes(broken))
    assert not whole(path)
    path.write_bytes(b"%PDF not a zip")
    assert whole(path)  # nothing to check


def test_what_the_site_lists_and_that_did_not_come() -> None:
    held = ["DCE/Reglement de consultation.pdf", "DCE/CCTP lot 1.pdf", "26-12 Annexe 1.xlsx"]
    listed = ["Règlement de consultation.pdf", "2. Annexe 1.xlsx", "CCTP lot 1.pdf"]
    assert absent(listed, held) == []
    assert absent([*listed, "CCTP lot 2.pdf", "BPU.xlsx"], held) == ["CCTP lot 2.pdf", "BPU.xlsx"]
    assert absent(["RC.pdf"], ["2026 RC v2.pdf"]) == []
    assert absent(["Plan RDC.pdf"], ["RC.pdf"]) == ["Plan RDC.pdf"]


def test_a_zip_is_said_with_what_it_holds(tmp_path: Path) -> None:
    """« 1 fichier » worried the person: eight documents were in it."""
    path = tmp_path / "DCE.zip"
    path.write_bytes(zipped(**{"a/": b"", "a/RC.pdf": b"x", "a/CCTP.pdf": b"y", "Plan.pdf": b"z"}))
    docs, text = described([path])
    assert docs == ["a/RC.pdf", "a/CCTP.pdf", "Plan.pdf"]
    assert text == "3 documents dans 1 ZIP : RC, CCTP"
    alone = tmp_path / "RC.pdf"
    alone.write_bytes(b"%PDF")
    assert described([alone]) == (["RC.pdf"], "1 document : RC")
    assert described([path, alone])[1] == "4 documents : RC, CCTP"
