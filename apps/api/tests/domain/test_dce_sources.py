from datetime import UTC, datetime

import pytest

from app.domain.dce_sources import (
    PageFacts,
    consultation_url,
    download_url,
    format_size,
    guide,
    parse_deadline,
    parse_size,
    recognize,
    same_reference,
    same_subject,
    search_url,
    search_word,
    terms_url,
    watch_change,
    watch_state,
)

PLACE = "https://www.marches-publics.gouv.fr"


@pytest.mark.parametrize(
    ("url", "site", "cid", "code"),
    [
        (f"{PLACE}/entreprise/consultation/3091292?orgAcronyme=h8j", "PLACE", "3091292", "h8j"),
        (
            f"{PLACE}/app.php/entreprise/consultation/3094882?orgAcronyme=f5j",
            "PLACE",
            "3094882",
            "f5j",
        ),
        (
            f"{PLACE}/?page=Entreprise.EntrepriseDetailConsultation&id=3094882&orgAcronyme=f5j",
            "PLACE",
            "3094882",
            "f5j",
        ),
        (
            f"{PLACE}/?page=Entreprise.EntrepriseAdvancedSearch&AllCons&id=3064274&orgAcronyme=f2h",
            "PLACE",
            "3064274",
            "f2h",
        ),
        (
            "https://marches.maximilien.fr/entreprise/consultation/948922?orgAcronyme=p1v",
            "Maximilien",
            "948922",
            "p1v",
        ),
        (
            "https://marches.megalis.bretagne.bzh/entreprise/consultation/241683?orgAcronyme=f9x",
            "Mégalis Bretagne",
            "241683",
            "f9x",
        ),
        (
            "https://marches.ternum-bfc.fr/entreprise/consultation/695276?orgAcronyme=e9m",
            "Territoires numériques BFC",
            "695276",
            "e9m",
        ),
        (
            "https://demat-ampa.fr/entreprise/consultation/611232?orgAcronyme=PP295",
            "AMPA",
            "611232",
            "PP295",
        ),
        (
            "https://marchespublics.exemple-region.fr/entreprise/consultation/42?orgAcronyme=z9z",
            "marchespublics.exemple-region.fr",
            "42",
            "z9z",
        ),
    ],
)
def test_atexo_links_seen_in_notices(url: str, site: str, cid: str, code: str) -> None:
    src = recognize(url)
    assert src is not None
    assert src.platform == "atexo"
    assert src.site == site
    assert (src.consultation_id, src.org_acronym) == (cid, code)
    assert src.automatic and not src.home_only


@pytest.mark.parametrize(
    "url", [f"{PLACE}/?page=Entreprise.AccueilEntreprise", "https://marches.maximilien.fr"]
)
def test_atexo_home_is_not_automatic(url: str) -> None:
    src = recognize(url)
    assert src is not None
    assert src.platform == "atexo"
    assert not src.automatic
    assert src.home_only


def test_other_platforms() -> None:
    aws = recognize(
        "https://www.marches-publics.info/mpiaws/index.cfm?fuseaction=dematEnt.login"
        "&amp;type=DCE&amp;IDM=1878216"
    )
    assert aws is not None and aws.platform == "aws"
    assert "&amp;" not in aws.url and "IDM=1878216" in aws.url
    assert not aws.automatic and not aws.home_only
    gm = recognize("https://gm.aws-achat.info//avis/index.cfm?fuseaction=dematEnt.login&IDM=7195")
    assert gm is not None and gm.platform == "aws"
    for url in (
        "https://www.achatpublic.com/sdm/ent/gen/ent_detail.do?PCSLID=CSL_2026_EgiMsoXRrb",
        "https://www.achatpublic.com/sdm/ent2/gen/ficheCsl.action?PCSLID=CSL_2026_l0LUrAK4iD",
    ):
        ap = recognize(url)
        assert ap is not None and ap.platform == "achatpublic"
    emp = recognize(
        "https://brl.e-marchespublics.com/pack/annonce_marche_public_34156_1186318.html"
    )
    assert emp is not None and emp.platform == "e_marchespublics"
    ms = recognize("https://www.marches-securises.fr")
    assert ms is not None and ms.platform == "marches_securises" and ms.home_only
    other = recognize("https://exemple.fr/dce")
    assert other is not None and other.platform == "other" and other.site == "exemple.fr"
    assert not other.home_only


def test_dirty_links() -> None:
    src = recognize(f"  {PLACE}/entreprise/consultation/3091292?orgAcronyme=H8J#pub  ")
    assert src is not None
    assert (src.consultation_id, src.org_acronym) == ("3091292", "H8J")
    assert src.url == f"{PLACE}/entreprise/consultation/3091292?orgAcronyme=H8J"
    assert src.automatic
    for bad in (None, "", "   ", "ftp://x/entreprise/consultation/1?orgAcronyme=a", "pas un lien"):
        assert recognize(bad) is None


def test_host_keeps_its_port_and_site_drops_it() -> None:
    src = recognize("http://127.0.0.1:8765/entreprise/consultation/1001?orgAcronyme=t1x")
    assert src is not None and src.automatic
    assert (src.scheme, src.host, src.site) == ("http", "127.0.0.1:8765", "127.0.0.1")


def test_urls_built_for_the_robot() -> None:
    src = recognize(
        f"{PLACE}/?page=Entreprise.EntrepriseDetailConsultation&id=3094882&orgAcronyme=f5j"
    )
    assert src is not None
    assert consultation_url(src) == f"{PLACE}/entreprise/consultation/3094882?orgAcronyme=f5j"
    assert download_url(src) == (
        f"{PLACE}/index.php?page=Entreprise.EntrepriseDemandeTelechargementDce"
        "&id=3094882&orgAcronyme=f5j"
    )
    # ledger ruling (pre-flight): the dialog links to the platform's terms
    assert terms_url(src) == f"{PLACE}/entreprise/footer/conditions-utilisation"
    aws = recognize("https://www.marches-publics.info/x")
    assert aws is not None and terms_url(aws) is None


def test_sizes() -> None:
    assert parse_size("10,56 Mo") == round(10.56 * 1048576)
    assert parse_size("738 Mo") == 738 * 1048576
    assert parse_size("136,42 Ko") == round(136.42 * 1024)
    assert parse_size("1,2 Go") == round(1.2 * 1024**3)
    assert parse_size("11.5 Mo") == round(11.5 * 1048576)
    assert parse_size("Mo") is None
    assert parse_size(None) is None
    assert format_size(250 * 1048576) == "250 Mo"
    assert format_size(738 * 1048576) == "738 Mo"
    assert format_size(round(1.2 * 1024**3)) == "1,2 Go"


def test_deadline() -> None:
    assert parse_deadline("30/11/2026 12:00") == datetime(2026, 11, 30, 11, 0, tzinfo=UTC)
    assert parse_deadline("Date limite : 18/06/2027 12:00 (heure de Paris)") == datetime(
        2027, 6, 18, 10, 0, tzinfo=UTC
    )
    assert parse_deadline("bientôt") is None
    assert parse_deadline(None) is None


def test_guides() -> None:
    assert guide("aws", None) == (
        "1. Cliquez sur « retirer le DCE en mode anonyme ».",
        "2. Tapez le code affiché, puis « Retrait anonyme ».",
        "3. Enregistrez tous les fichiers et glissez-les ci-dessous.",
    )
    assert guide("other", "26/BAT2102/02")[0] == (
        "1. Trouvez la consultation (référence : 26/BAT2102/02)."
    )
    assert guide("marches_securises", None)[0] == "1. Trouvez la consultation."
    assert len(guide("achatpublic", None)) == 3
    assert len(guide("e_marchespublics", None)) == 3


def test_watch_change() -> None:
    deadline = datetime(2026, 11, 30, 11, 0, tzinfo=UTC)
    now = datetime(2026, 11, 14, 5, 40, tzinfo=UTC)
    previous = watch_state(PageFacts("10,56 Mo", deadline, False), now)
    assert previous == {
        "size_label": "10,56 Mo",
        "deadline_at": "2026-11-30T11:00:00+00:00",
        "checked_at": "2026-11-14T05:40:00+00:00",
        "failures": 0,
        "stopped": False,
    }
    same = watch_change(previous, PageFacts("10,56 Mo", deadline, False))
    assert not same.size_changed and not same.deadline_changed
    size = watch_change(previous, PageFacts("10,60 Mo", deadline, False))
    assert size.size_changed and not size.deadline_changed
    later = datetime(2026, 12, 5, 11, 0, tzinfo=UTC)
    moved = watch_change(previous, PageFacts("10,56 Mo", later, False))
    assert moved.deadline_changed and moved.new_deadline == later
    blank = watch_change(previous, PageFacts(None, None, False))
    assert not blank.size_changed and not blank.deadline_changed
    first = watch_change(None, PageFacts("10,56 Mo", deadline, False))
    assert not first.size_changed and not first.deadline_changed


# ---------- final review: C1, I2, M6 -------------------------------------------------------


def test_known_atexo_hosts_upgrade_to_https() -> None:
    src = recognize("http://www.marches-publics.gouv.fr/entreprise/consultation/1?orgAcronyme=a")
    assert src is not None and src.scheme == "https" and src.url.startswith("https://")
    assert src.known
    unknown = recognize("https://atexo.exemple.fr/entreprise/consultation/1?orgAcronyme=a")
    assert unknown is not None and unknown.automatic and not unknown.known


def test_control_characters_refused() -> None:
    assert recognize("https://www.marches-publics.gouv.fr/a\x00b") is None
    assert recognize("https://www.marches-publics.gouv.fr/a\nb") is None


def test_keys_are_case_insensitive() -> None:
    src = recognize(
        f"{PLACE}/?page=entreprise.EntrepriseAdvancedSearch&allcons&id=3&orgacronyme=f2h"
    )
    assert src is not None and src.automatic
    assert (src.consultation_id, src.org_acronym) == ("3", "f2h")


def test_only_ascii_digits() -> None:
    src = recognize(f"{PLACE}/entreprise/consultation/３０９?orgAcronyme=a")
    assert src is not None and not src.automatic


def test_the_buyer_code_is_encoded_in_built_urls() -> None:
    src = recognize(f"{PLACE}/entreprise/consultation/1?orgAcronyme=a%26x%3D1")
    assert src is not None and src.org_acronym == "a&x=1"
    assert download_url(src).endswith("&id=1&orgAcronyme=a%26x%3D1")
    assert consultation_url(src).endswith("?orgAcronyme=a%26x%3D1")


def test_default_port_dropped() -> None:
    src = recognize(
        "https://www.marches-publics.gouv.fr:443/entreprise/consultation/1?orgAcronyme=a"
    )
    assert src is not None and src.host == "www.marches-publics.gouv.fr"


def test_each_link_is_counted_under_its_platform() -> None:
    """« Plateformes des DCE » (admin, 24/11): where the DCE are, robot or guided."""
    from app.domain.dce_sources import platform_group

    def group(url: str | None) -> tuple[str, str]:
        return platform_group(recognize(url))

    assert group(
        "https://www.marches-publics.gouv.fr/entreprise/consultation/1?orgAcronyme=a1b"
    ) == ("PLACE", "robot")
    assert group("https://marches.maximilien.fr/entreprise/consultation/9?orgAcronyme=x") == (
        "Maximilien",
        "robot",
    )
    # an Atexo look-alike Pilao does not know: never visited by the robot
    assert group("https://marches.inconnu.fr/entreprise/consultation/3?orgAcronyme=z") == (
        "marches.inconnu.fr",
        "guided",
    )
    assert group("https://www.marches-publics.info/mpiaws/index.cfm?IDM=1") == (
        "AWS (marches-publics.info)",
        "guided",
    )
    assert group("https://www.achatpublic.com/sdm/ent/gen/ent_detail.do?PCSLID=1") == (
        "achatpublic.com",
        "guided",
    )
    assert group("https://www.e-marchespublics.com/x") == ("e-marchespublics.com", "guided")
    assert group("https://www.marches-securises.fr/x") == ("Marchés Sécurisés", "guided")
    assert group("https://acheteur.example.fr/dce") == ("acheteur.example.fr", "guided")
    assert group(None) == ("Sans lien vers le DCE", "none")


# ---------- the search by reference (ADR-063) -----------------------------------------------


@pytest.mark.parametrize(
    ("reference", "word"),
    [
        ("2026114A", "2026114A"),
        ("  26 DMG  271 ", "26 DMG 271"),
        ("PPP1ZD-87/6199/2026-10-CC", "2026-10-CC"),  # the BOAMP form's own prefix
        ("PPP1T0-137/6066/CAC-2026/20-AO", "CAC-2026/20-AO"),
        ("MAPA/TVX/PLA-SPOR/2026-12", "MAPA/TVX/PLA-SPOR/2026-12"),
        ("INRAEPACA -2026 -24", "INRAEPACA-2026-24"),  # PLACE writes it without these spaces
        ("26", None),  # too short to find anything
        ("", None),
        (None, None),
    ],
)
def test_search_word(reference: str | None, word: str | None) -> None:
    assert search_word(reference) == word


@pytest.mark.parametrize(
    ("notice", "found", "same"),
    [
        ("2026/035", "2026-035", True),
        ("test-1001 ", "TEST-1001", True),
        ("PPP1ZD-87/6199/2026-10-CC", "2026-10-CC", True),
        ("202607", "2026079", False),
        ("2026-10", "2026-10-CC", False),
        ("--", "", False),
    ],
)
def test_same_reference(notice: str, found: str, same: bool) -> None:
    assert same_reference(notice, found) is same


def test_search_url_on_atexo_only() -> None:
    place = recognize("https://www.marches-publics.gouv.fr")
    assert place is not None and place.searchable
    assert search_url(place, "PPP1ZD-87/6199/AO 2026_151") == (
        "https://www.marches-publics.gouv.fr/?page=Entreprise.EntrepriseAdvancedSearch"
        "&searchAnnCons&keyWord=AO%202026_151"
    )
    assert search_url(place, None) is None
    direct = recognize(
        "https://www.marches-publics.gouv.fr/entreprise/consultation/1?orgAcronyme=a"
    )
    assert direct is not None and not direct.searchable
    aws = recognize("https://www.marches-publics.info")
    assert aws is not None and not aws.searchable and search_url(aws, "2026114A") is None


@pytest.mark.parametrize(
    ("notice", "found", "same"),
    [
        ("Nettoyage des locaux", "NETTOYAGE DES LOCAUX - Ville de Lyon", True),
        ("Maîtrise d'œuvre pour l'école des Bois", "Maitrise d'œuvre pour l'ecole des bois", True),
        ("Travaux de voirie", "Nettoyage des vitres", False),
        ("Marché de services", "Marché de travaux", False),  # « marché » says nothing
        ("Mise en œuvre", "MISE EN OEUVRE DU PLAN", True),
        ("Nettoyage des locaux", "Rénovation des locaux de la mairie", False),  # one word of two
        ("Gardiennage", "Gardiennage du site des Alpilles", True),
        ("AMO", "Nettoyage", False),
    ],
)
def test_same_subject(notice: str, found: str, same: bool) -> None:
    assert same_subject(notice, found) is same


@pytest.mark.parametrize(
    ("url", "site"),
    [
        ("https://marchespublics596280.fr", "Marchés publics 59-62-80"),
        ("https://marchespublics.ain.fr/", "Marchés publics de l'Ain"),
    ],
)
def test_sites_added_after_a_real_look(url: str, site: str) -> None:
    src = recognize(url)
    assert src is not None and src.known and src.site == site and src.url.startswith("https://")


def test_guide_of_an_atexo_home_page() -> None:
    home = recognize("https://www.marches-publics.gouv.fr")
    assert home is not None
    first = guide("atexo", "PPP1ZD-87/6199/2026-10-CC", home_only=home.home_only)[0]
    assert first == (
        "1. Trouvez la consultation (référence : 2026-10-CC), puis cliquez sur « Dossier de "
        "consultation »."
    )
    assert guide("atexo", None, home_only=True)[0] == (
        "1. Trouvez la consultation, puis cliquez sur « Dossier de consultation »."
    )
    assert guide("atexo", "2026-10-CC")[0] == "1. Cliquez sur « Dossier de consultation »."
