"""The assistant reads the whole dossier (ADR-075): the analysis, the comments, the pieces of
the DCE with their page, the memoir, the prices; and the notices, the papers, the profile."""

from collections.abc import Callable
from datetime import timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import update
from sqlalchemy.orm import Session

from app.db.models import MemoirSection
from tests.api.crm_helpers import crm_company, set_modules
from tests.api.test_analysis import CCTP, DEADLINE, RC, SRC_CCTP, SRC_RC
from tests.api.test_analysis_comments import P1, P2, Reviewer, model
from tests.api.test_assistant_tools import ALL, offered, use
from tests.api.test_bids import deposit, new_bid, zipped
from tests.api.test_dossier_follows import noticed
from tests.api.test_price_right import colleague_of
from tests.api.test_tenders import company, load, notice, scorer
from tests.conftest import FakeQueue, Outbox

__all__ = ["model", "scorer"]
Factory = Callable[[], TestClient]
HOSPITAL = "Nettoyage du groupement hospitalier"
EXTRA: dict[str, Any] = {
    "site_visit": {"mandatory": True, "dates": [], "details": "Sur rendez-vous", "source": P2},
    "required_documents": [
        {"name": "Attestation URSSAF", "phase": "candidature", "source": P1},
        {"name": "Mémoire technique", "phase": "offre", "source": P1},
    ],
    "watch_points": [
        {
            "title": "Pénalités élevées",
            "text": "500 € par jour de retard",
            "severity": "warning",
            "source": P2,
        }
    ],
}


@pytest.fixture
def c(make_client: Factory, outbox: Outbox, db: Session) -> TestClient:
    return crm_company(make_client, outbox, db, modules=ALL)


@pytest.fixture
def bid(c: TestClient, queue: FakeQueue, model: Reviewer) -> str:
    model.extra = EXTRA
    made = new_bid(c, title=HOSPITAL)
    deposit(c, made, ("dce.zip", zipped({SRC_RC: RC, SRC_CCTP: CCTP})))
    queue.drain_dce()
    queue.drain_analyses()
    return made


def part(c: TestClient, name: str, what: str = "hospitalier") -> Any:
    out = use(c, "read_tender", what=what, part=name)
    assert out["ok"], out
    return out["facts"]


# ---------- the dossier --------------------------------------------------------------------


def test_what_the_analysis_says_is_answered(c: TestClient, bid: str) -> None:
    out = use(c, "read", what="le dossier hospitalier")  # the plain reading says it already
    facts = out["facts"]
    assert facts["analyse"] == "prête" and facts["criteres"] == [
        "Valeur technique : 60 % (RC.pdf, page 2)",
        "Prix : 40 % (RC.pdf, page 2)",
    ]
    assert facts["visite"].startswith("obligatoire")
    assert facts["points_de_vigilance"] == 1 and facts["pieces_a_fournir"] == 2
    assert facts["avis_go_no_go"].endswith("/100")
    assert facts["prochaine_etape"]
    same = use(c, "read_tender", what="hospitalier")
    assert same["facts"] == facts
    assert same["open"] is None or same["open"].startswith(f"/dossiers/{bid}")


def test_each_part_of_the_dossier_is_read_with_its_page(c: TestClient, bid: str) -> None:
    assert part(c, "requirements")["exigences"] == [
        "Nettoyage quotidien des bureaux avant 8h (CCTP.pdf, page 1)",
        "Vitrerie intérieure trimestrielle (CCTP.pdf, page 2)",
    ]
    papers = part(c, "documents")["pieces"]
    assert papers[0]["piece"] == "Attestation URSSAF (RC.pdf, page 1)"
    assert papers[0]["etat"] and papers[1]["phase"] == "offre"
    (watch,) = part(c, "watch_points")["points"]
    assert "Pénalités élevées" in watch and "500 € par jour" in watch and "page 2" in watch
    outline = part(c, "memoir")
    assert outline["plan_impose"] == ["1. Moyens", "2. Méthodologie"]
    assert outline["memoire"] == "pas encore préparé"
    files = part(c, "files")
    assert {f["fichier"] for f in files["fichiers"]} == {"RC.pdf", "CCTP.pdf"}
    assert "manques" in part(c, "missing")


def test_a_chapter_of_the_memoir_is_read(c: TestClient, bid: str, db: Session) -> None:
    before = use(c, "read_chapter", what="hospitalier", chapter="méthodologie")
    assert not before["ok"] and "pas encore" in before["facts"]["probleme"]
    assert c.post(f"/bids/{bid}/memoir").status_code == 201
    assert part(c, "memoir")["chapitres"] == [
        "1. Moyens : à rédiger",
        "2. Méthodologie : à rédiger",
    ]
    db.execute(
        update(MemoirSection)
        .where(MemoirSection.title == "2. Méthodologie")
        .values(content_md="## 2. Méthodologie\n\nNous passons avant 8 h.", status="ready")
    )
    db.commit()
    read = use(c, "read_chapter", what="hospitalier", chapter="la méthodologie")
    assert "avant 8 h" in read["facts"]["texte"] and read["open"].endswith("onglet=memoire")
    assert use(c, "read_chapter", what="hospitalier", chapter="prix")["facts"]["chapitres"]


def test_the_comments_are_read_and_one_is_noted_for_free(c: TestClient, bid: str) -> None:
    before = c.get("/credits").json()["total"]
    out = use(c, "note_on_tender", what="hospitalier", text="Nous répondons au lot 2")
    assert out["ok"] and "relanc" in out["facts"]["pour_l_appliquer"].lower()
    assert out["open"] == f"/dossiers/{bid}?onglet=analyse"
    assert c.get("/credits").json()["total"] == before
    (told,) = part(c, "comments")["commentaires"]
    assert "Nous répondons au lot 2" in told["commentaire"] and told["etat"]
    assert c.get(f"/bids/{bid}/analysis").json()["comments"][0]["text"] == "Nous répondons au lot 2"


def test_the_date_and_where_it_comes_from(
    c: TestClient, queue: FakeQueue, model: Reviewer, bid: str, db: Session
) -> None:
    moved = noticed(c, db, DEADLINE - timedelta(days=22), title="Gymnase")
    deposit(c, moved, ("dce.zip", zipped({SRC_RC: RC, SRC_CCTP: CCTP})))
    queue.drain_dce()
    queue.drain_analyses()
    facts = part(c, "summary", "Gymnase")
    assert "reportée" in facts["date_limite_changee"] and "avant" in facts["date_limite_changee"]


def test_words_are_found_in_the_pieces(c: TestClient, bid: str) -> None:
    out = use(c, "search_tender", what="hospitalier", words="vitreries trimestre")
    first, *_ = out["facts"]["extraits"]
    assert first["ou"] == "CCTP.pdf, page 2" and "vitrerie interieure" in first["texte"]
    page = use(c, "search_tender", what="hospitalier", file="règlement RC", page=1)
    assert "Ville de Lyon" in page["facts"]["extraits"][0]["texte"]
    none = use(c, "search_tender", what="hospitalier", words="piscine olympique")
    assert none["ok"] and none["facts"]["extraits"] == [] and none["facts"]["rien_trouve"]
    asked = use(c, "search_tender", what="hospitalier")
    assert not asked["ok"] and asked["facts"]["a_demander"]


def test_a_dossier_without_its_analysis_says_so(c: TestClient) -> None:
    new_bid(c, title="École Jules Ferry")
    facts = part(c, "requirements", "Jules Ferry")
    assert "pas encore" in facts["analyse"] and "exigences" not in facts


def test_the_open_screen_is_enough(c: TestClient, bid: str) -> None:
    ref = f"r-{bid.replace('-', '')[:8]}"
    assert part(c, "criteria", ref)["criteres"][0].startswith("Valeur technique")


def test_prices_stay_closed_to_whom_does_not_see_them(
    c: TestClient, make_client: Factory, outbox: Outbox, db: Session, bid: str
) -> None:
    assert "prix" in part(c, "prices")
    other = colleague_of(c, make_client, outbox, sees_prices=False)
    out = use(other, "read_tender", what="hospitalier", part="prices")
    assert not out["ok"] and "prix" in out["facts"]["probleme"]


def test_another_company_finds_nothing(
    make_client: Factory, outbox: Outbox, db: Session, bid: str
) -> None:
    other = crm_company(make_client, outbox, db, n=2, modules=ALL)
    for name, more in (
        ("read_tender", {}),
        ("search_tender", {"words": "vitrerie"}),
        ("note_on_tender", {"text": "x"}),
    ):
        out = use(other, name, what="hospitalier", **more)
        assert not out["ok"] and "extraits" not in out["facts"]


# ---------- around the dossier ---------------------------------------------------------------


def test_the_notices_are_listed_with_their_score(
    make_client: Factory, outbox: Outbox, db: Session, queue: FakeQueue, scorer: Any
) -> None:
    c = company(make_client, outbox, queue)

    set_modules(db, "user1@example.fr", ["veille", "assistant"])
    load(db, queue, outbox, notice("n-1", title="Nettoyage de la mairie"))
    out = use(c, "notices")
    assert out["ok"] and out["facts"]["nombre"] == 1
    (row,) = out["facts"]["annonces"]
    assert row["objet"] == "Nettoyage de la mairie" and row["date_limite"]
    assert out["open"].startswith("/annonces")
    assert use(c, "notices", words="piscine")["facts"]["nombre"] == 0


def test_the_papers_and_the_company(c: TestClient) -> None:
    papers = use(c, "company", part="papers")["facts"]
    assert papers["documents"] == [] and papers["il_manque"]
    profile = use(c, "company", part="profile")["facts"]
    assert profile["nom"] and "profil_rempli" in profile


def test_what_is_to_do_covers_the_tenders(c: TestClient, bid: str) -> None:
    said = [t["quoi"] for t in use(c, "to_do")["facts"]["a_traiter"]]
    assert any(HOSPITAL in title for title in said)


def test_the_tools_follow_the_modules(make_client: Factory, outbox: Outbox, db: Session) -> None:
    tender = {"read_tender", "search_tender", "note_on_tender"}
    crm = crm_company(make_client, outbox, db, modules=("crm", "assistant"))
    assert not (tender | {"notices"}) & offered(crm)
    bids = crm_company(make_client, outbox, db, n=2, modules=("reponse", "assistant"))
    assert tender | {"to_do", "company"} <= offered(bids) and "notices" not in offered(bids)
