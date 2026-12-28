"""Which links of a page are the files of the DCE. Never the ones that sign in, deposit an offer,
ask a question or pay."""

from typing import Any

from pilao_dce.links import Element, choose, file_name

PAGE = "https://www.marches-publics.info/mpiaws/index.cfm?fuseaction=dce.cnxAnonyme&IDM=1"


def el(text: str = "", href: str = "", **more: Any) -> Element:
    return Element(n=more.pop("n", 0), tag=more.pop("tag", "a"), text=text, href=href, **more)


def taken(*elements: Element) -> list[str]:
    numbered = [Element(**{**e.__dict__, "n": n}) for n, e in enumerate(elements)]
    return [e.text or e.href for e in choose(numbered, PAGE)]


def test_every_file_is_taken() -> None:
    assert taken(
        el("RC.pdf", "/mpiaws/index.cfm?fuseaction=dce.fichier&id=1"),
        el("CCTP lot 1.docx (1,2 Mo)", "/mpiaws/index.cfm?fuseaction=dce.fichier&id=2"),
        el("", "/dce/2026/plans.zip", title="Plans"),
        el("Télécharger", "javascript:get(4)"),
        el("Télécharger", "", tag="button", onclick="get(5)"),
    ) == ["RC.pdf", "CCTP lot 1.docx (1,2 Mo)", "/dce/2026/plans.zip", "Télécharger", "Télécharger"]


def test_the_whole_dce_is_enough() -> None:
    rows = (el("RC.pdf", "/f/1"), el("CCTP.pdf", "/f/2"))
    assert taken(*rows, el("Tout télécharger", "/f/all")) == ["Tout télécharger"]
    assert taken(el("Télécharger le dossier complet", "/f/z"), *rows) == [
        "Télécharger le dossier complet"
    ]
    assert taken(el("Télécharger l'ensemble des pièces (ZIP)", "/z"), *rows) == [
        "Télécharger l'ensemble des pièces (ZIP)"
    ]


def test_a_dce_among_other_files_does_not_hide_them() -> None:
    assert taken(el("DCE.zip", "/f/1"), el("Additif 1.pdf", "/f/2")) == ["DCE.zip", "Additif 1.pdf"]


def test_what_is_not_a_file_is_never_clicked() -> None:
    assert (
        taken(
            el("S'identifier pour télécharger le DCE", "/login"),
            el("Je m'inscris", "/inscription.pdf"),
            el("Déposer un pli", "/depot"),
            el("Télécharger l'outil de dépôt", "/outil.zip"),
            el("Poser une question", "/question"),
            el("Documentation sur les dépôts", "/doc/depots.pdf"),
            el("Guide d'utilisation.pdf", "/doc/guide.pdf"),
            el("Service DUME", "/dume"),
            el("Conditions générales d'utilisation", "/cgu.pdf"),
            el("Payer et télécharger", "/pay"),
            el("Télécharger Adobe Reader", "https://get.adobe.com/reader/"),
            el("support@aws-france.com", "mailto:support@aws-france.com"),
            el("Retour", "/"),
            el("Rafraîchir", "javascript:captcha()"),
            el("RETRAIT IDENTIFIE", "", tag="input"),
        )
        == []
    )


def test_a_file_whose_name_looks_like_a_button_is_a_file() -> None:
    names = ["Questions-réponses.pdf", "Notice technique.pdf", "Avis de publicité.pdf", "DUME.xml"]
    assert taken(*[el(name, f"/f/{n}") for n, name in enumerate(names)]) == names


def test_the_same_target_is_taken_once() -> None:
    assert taken(el("RC.pdf", "/f/1"), el("Télécharger", "/f/1")) == ["RC.pdf"]


def test_a_file_on_another_site_is_left() -> None:
    assert taken(el("modele.pdf", "https://www.economie.gouv.fr/modele.pdf")) == []
    assert taken(el("RC.pdf", "https://dl.marches-publics.info/RC.pdf")) == ["RC.pdf"]


def test_a_piece_named_without_extension_when_nothing_better_is_there() -> None:
    page = [el("Règlement de la consultation", "/x/1"), el("Pièces communes", "/x/2")]
    assert taken(*page, el("Mentions légales", "/x/3")) == [
        "Règlement de la consultation",
        "Pièces communes",
    ]
    assert taken(*page, el("DCE.zip", "/x/4")) == ["DCE.zip"]


def test_links_that_only_differ_by_their_script_are_all_files() -> None:
    """« href="javascript:void(0)" » on every line: only the first one was taken."""
    void = [
        el("RC.pdf", "javascript:void(0)", onclick="get(1)"),
        el("CCTP.pdf", "javascript:void(0)", onclick="get(2)"),
        el("BPU.xlsx", "javascript:;", onclick="get(3)"),
        el("CCAP.pdf", "/page", onclick="get(4);return false"),
        el("AE.docx", "/page", onclick="get(5);return false"),
    ]
    assert taken(*void) == ["RC.pdf", "CCTP.pdf", "BPU.xlsx", "CCAP.pdf", "AE.docx"]
    assert taken(void[0], el("Télécharger", "javascript:void(0)", onclick="get(1)")) == ["RC.pdf"]
    same = el("Télécharger", "#")  # its script is not written on it
    assert taken(same, same, same) == ["Télécharger"] * 3


def test_the_name_of_a_file_in_a_text() -> None:
    assert file_name("CCTP lot 1.docx (1.2 Mo)") == "CCTP lot 1.docx"
    assert file_name("Télécharger") is None
