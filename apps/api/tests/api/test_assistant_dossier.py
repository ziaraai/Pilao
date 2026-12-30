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
from tests.api.test_assistant_tools import ALL, offered, talk, use
from tests.api.test_bids import deposit, new_bid, zipped
from tests.api.test_dossier_follows import noticed
from tests.api.test_price_right import colleague_of
from tests.api.test_tenders import company, load, notice, scorer
from tests.conftest import FakeQueue, Outbox
from tests.documents_helpers import make_pdf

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
    assert "a_completer" in part(c, "missing")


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
    assert "avant 8 h" in read["facts"]["texte"] and "onglet=memoire&chapitre=" in read["open"]
    assert use(c, "read_chapter", what="hospitalier", chapter="prix")["facts"]["chapitres"]


def test_the_comments_are_read_and_one_is_noted_for_free(c: TestClient, bid: str) -> None:
    before = c.get("/credits").json()["total"]
    out = use(c, "note_on_tender", what="hospitalier", text="Nous répondons au lot 2")
    assert out["ok"] and "relanc" in out["facts"]["pour_l_appliquer"].lower()
    assert out["open"].startswith(f"/dossiers/{bid}?onglet=analyse")
    assert c.get("/credits").json()["total"] == before
    (told,) = part(c, "comments")["commentaires"]
    assert "Nous répondons au lot 2" in told["commentaire"] and told["etat"]
    assert c.get(f"/bids/{bid}/analysis").json()["comments"][0]["text"] == "Nous répondons au lot 2"


def comments(c: TestClient, bid: str) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = c.get(f"/bids/{bid}/analysis").json()["comments"]
    return found


def test_a_comment_goes_on_the_very_element(c: TestClient, bid: str) -> None:
    """« Écris sur ce point : pas de problème »: on that point, not on the whole analysis."""
    (watch,) = part(c, "watch_points")["points"]  # the words the model has read
    out = use(c, "note_on_tender", what="hospitalier", item=watch, text="Pas de problème pour nous")
    assert out["ok"], out
    (made,) = comments(c, bid)
    assert (made["point"], made["item"]) == ("watch_points", "500 € par jour de retard")
    assert (made["verdict"], made["waiting"]) == ("noted", True)
    assert out["facts"]["sur"] == "Pénalités élevées"
    assert out["open"] == f"/dossiers/{bid}?onglet=analyse&commentaire={made['id']}"
    # heard twice: still one
    use(c, "note_on_tender", what="hospitalier", item=watch, text="Pas de problème pour nous")
    assert len(comments(c, bid)) == 1


@pytest.mark.parametrize(
    ("args", "point", "item"),
    [
        ({"item": "l'attestation URSSAF"}, "required_documents", "Attestation URSSAF"),
        ({"item": "la vitrerie trimestrielle"}, "requirements", "CCTP-2"),
        ({"item": "CCTP-1"}, "requirements", "CCTP-1"),
        ({"item": "la visite"}, "site_visit", None),
        ({"point": "site_visit"}, "site_visit", None),
        ({"item": "les critères de notation"}, "award_criteria", None),
        ({"point": "watch_points", "item": "les pénalités"}, "watch_points", "500 € par jour"),
        ({}, "all", None),
    ],
)
def test_the_element_is_found_by_its_words(
    c: TestClient, bid: str, args: dict[str, str], point: str, item: str | None
) -> None:
    out = use(c, "note_on_tender", what="hospitalier", text="C'est bon pour nous", **args)
    assert out["ok"], out
    (made,) = comments(c, bid)
    assert made["point"] == point and (made["item"] or "").startswith(item or "")
    assert (made["item"] is None) == (item is None)


def test_an_element_nobody_finds_is_asked_never_guessed(c: TestClient, bid: str) -> None:
    out = use(c, "note_on_tender", what="hospitalier", item="la fibre optique", text="Non")
    assert not out["ok"] and comments(c, bid) == []
    assert "Visite" in str(out["facts"]) and out["facts"]["a_demander"]


def test_a_comment_is_validated_on_a_word(
    c: TestClient, queue: FakeQueue, model: Reviewer, bid: str
) -> None:
    left = c.get("/credits").json()["total"]
    use(c, "note_on_tender", what="hospitalier", item="pénalités", text="Pas de problème")
    assert c.get("/credits").json()["total"] == left
    out = use(c, "settle_comment", what="hospitalier", do="validate")
    assert out["ok"], out
    assert c.get("/credits").json()["total"] == left - 1 and "1 crédit" in str(out["facts"])
    (made,) = comments(c, bid)
    assert (made["status"], made["text"]) == ("reading", "Pas de problème")
    assert out["open"].endswith(f"commentaire={made['id']}")
    model.review = {"verdict": "answer_only", "answer": "Le RC prévoit 500 € par jour."}
    queue.drain_reviews()
    (told,) = part(c, "comments")["commentaires"]
    assert told["reponse"].startswith("Le RC prévoit")
    again = use(c, "settle_comment", what="hospitalier", do="validate")
    assert not again["ok"] and c.get("/credits").json()["total"] == left - 1


def test_a_comment_is_written_and_validated_at_once(c: TestClient, bid: str) -> None:
    left = c.get("/credits").json()["total"]
    said = {"item": "la visite", "text": "Seulement le lot 1", "apply_now": True}
    out = use(c, "note_on_tender", what="hospitalier", **said)
    assert out["ok"] and [x["status"] for x in comments(c, bid)] == ["reading"]
    use(c, "note_on_tender", what="hospitalier", **said)  # the model repeats itself
    assert c.get("/credits").json()["total"] == left - 1 and len(comments(c, bid)) == 1


def test_several_comments_wait_and_which_one_is_asked(c: TestClient, bid: str) -> None:
    use(c, "note_on_tender", what="hospitalier", item="la visite", text="Lot 1")
    use(c, "note_on_tender", what="hospitalier", item="pénalités", text="Pas de problème")
    out = use(c, "settle_comment", what="hospitalier", do="validate", item="la visite")
    assert out["ok"]
    assert {x["label"]: x["status"] for x in comments(c, bid)} == {
        "Visite": "reading",
        "Pénalités élevées": "done",
    }
    gone = use(c, "settle_comment", what="hospitalier", do="remove", item="pénalités")
    assert gone["ok"] and [x["label"] for x in comments(c, bid)] == ["Visite"]


def test_the_company_s_version_is_kept_on_its_word(
    c: TestClient, queue: FakeQueue, model: Reviewer, bid: str
) -> None:
    model.review = {
        "verdict": "contradicted",
        "answer": "Le RC dit que la visite est obligatoire.",
        "source": P2,
        "value": {"mandatory": False, "dates": [], "details": None, "source": None},
    }
    said = {"item": "la visite", "text": "Pas obligatoire", "apply_now": True}
    use(c, "note_on_tender", what="hospitalier", **said)
    queue.drain_reviews()
    out = use(c, "settle_comment", what="hospitalier", do="keep")
    assert out["ok"], out
    sheet = c.get(f"/bids/{bid}/analysis").json()
    assert sheet["data"]["site_visit"]["mandatory"] is False
    assert sheet["comments"][0]["verdict"] == "company"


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


def test_what_the_analysis_says_comes_with_the_extracts(c: TestClient, bid: str) -> None:
    out = use(c, "search_tender", what="hospitalier", words="pénalités retard")
    said, *_ = out["facts"]["dit_par_l_analyse"]
    assert "500 € par jour de retard" in said and "page 2" in said
    assert list(out["facts"]).index("dit_par_l_analyse") < list(out["facts"]).index("extraits")
    many = "pénalités retard montant minimum calendaire plafond"  # synonyms: it holds a third
    assert (
        "500 €"
        in use(c, "search_tender", what="hospitalier", words=many)["facts"]["dit_par_l_analyse"][0]
    )
    none = use(c, "search_tender", what="hospitalier", words="piscine olympique")
    assert "dit_par_l_analyse" not in none["facts"]


def test_the_penalty_of_this_market_not_the_general_rule(
    c: TestClient, queue: FakeQueue, model: Reviewer
) -> None:
    """The CCAP recalls the rule of the CCAG, then sets it aside further down the same page:
    only the first one was given, and told (seen on a real tender)."""
    ccap = make_pdf(
        [
            [
                "Article 11 - Penalites",
                "Le CCAG prevoit en cas de retard une penalite de 1/3 000 par jour.",
                *["Le titulaire remet un compte rendu de chantier chaque semaine."] * 14,
                "11.3 - Penalites de retard",
                "Par derogation a l'article 19.2 du CCAG, tout retard entraine",
                "une penalite de 2/1 000 du montant du lot par jour,",
                "avec un minimum de 300 euros HT par jour.",
            ]
        ]
    )
    model.extra = EXTRA | {
        "watch_points": [
            {
                "title": "Pénalités de retard élevées",
                "text": "2/1 000 du montant du lot par jour, minimum 300 € HT par jour",
                "severity": "warning",
                "source": {"file": "DCE/CCAP.pdf", "page": 1},
            }
        ]
    }
    made = new_bid(c, title="Nettoyage de fin de chantier")
    deposit(c, made, ("dce.zip", zipped({SRC_RC: RC, SRC_CCTP: CCTP, "DCE/CCAP.pdf": ccap})))
    queue.drain_dce()
    queue.drain_analyses()
    facts = use(c, "search_tender", what="fin de chantier", words="pénalités retard")["facts"]
    assert "2/1 000" in facts["dit_par_l_analyse"][0]
    first = facts["extraits"][0]
    assert first["ou"] == "CCAP.pdf, page 1"
    assert first["texte"].index("2/1 000") < first["texte"].index("1/3 000")
    assert (
        "300 euros HT par jour." in first["texte"] and "s'applique à ce marché" in first["deroge"]
    )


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


# ---------- the analysis again, and what changed (ADR-077) ----------------------------------


def told_later(c: TestClient, talk_id: str) -> list[dict[str, Any]]:
    entries = c.get(f"/assistant/conversations/{talk_id}").json()["entries"]
    return [e for e in entries if e["follow"]]


def test_the_analysis_runs_again_and_tells_what_changed(
    c: TestClient, queue: FakeQueue, model: Reviewer, bid: str
) -> None:
    first = part(c, "changes")
    assert "première" in first["changements"]
    prices = {p["action"]: p["credits"] for p in c.get("/credits").json()["prices"]}
    price = prices["dce_analysis"]
    left = c.get("/credits").json()["total"]
    talk_id = talk(c)
    said = {"what": "hospitalier", "comment": "Nous répondons au lot 2"}
    out = use(c, "rerun_analysis", talk_id, **said)
    assert out["ok"], out
    assert out["open"] == f"/dossiers/{bid}?onglet=analyse"
    assert c.get("/credits").json()["total"] == left - price
    assert f"{price} crédit" in str(out["facts"])
    assert [x["text"] for x in comments(c, bid)] == ["Nous répondons au lot 2"]
    assert c.get(f"/assistant/conversations/{talk_id}").json()["pending"] is True
    again = use(c, "rerun_analysis", talk_id, **said)  # heard twice
    assert not again["ok"] and c.get("/credits").json()["total"] == left - price

    model.extra = EXTRA | {
        "site_visit": {"mandatory": False, "dates": [], "details": None, "source": P2},
        "watch_points": [
            *EXTRA["watch_points"],
            {
                "title": "Reprise du personnel",
                "text": "Onze agents à reprendre, annexe 7",
                "severity": "warning",
                "source": P2,
            },
        ],
    }
    queue.drain_analyses()
    (told,) = told_later(c, talk_id)
    assert "est prête" in told["text"]
    assert "Visite : pas obligatoire, avant c'était obligatoire" in told["text"]
    assert "Reprise du personnel" in told["text"]
    assert told["cards"][0]["id"] == bid
    assert c.get(f"/assistant/conversations/{talk_id}").json()["pending"] is False
    changed = part(c, "changes")["changements"]
    assert [x.split(" : ")[0] for x in changed] == ["Visite", "Nouveau, point de vigilance"]
    sheet = c.get(f"/bids/{bid}/analysis").json()
    assert [(x["kind"], x["label"], x["before"], x["after"]) for x in sheet["changes"]] == [
        ("changed", "Visite", "obligatoire", "pas obligatoire"),
        (
            "new",
            "Point de vigilance",
            None,
            "Reprise du personnel : Onze agents à reprendre, annexe 7",
        ),
    ]
    assert sheet["changes"][0]["source"]["page"] == 2


def test_an_analysis_that_fails_is_told_too(
    c: TestClient, queue: FakeQueue, model: Reviewer, bid: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.ai import llm

    talk_id = talk(c)
    left = c.get("/credits").json()["total"]
    assert use(c, "rerun_analysis", talk_id, what="hospitalier")["ok"]

    def broke(*a: Any, **k: Any) -> Any:
        raise llm.LlmError("Aucun modèle d'IA configuré.")

    monkeypatch.setattr(llm, "complete", broke)
    queue.drain_analyses()
    (told,) = told_later(c, talk_id)
    assert "n'a pas abouti" in told["text"] and "Aucun modèle" in told["text"]
    assert c.get("/credits").json()["total"] == left


def test_a_validated_comment_tells_what_the_dce_says(
    c: TestClient, queue: FakeQueue, model: Reviewer, bid: str
) -> None:
    talk_id = talk(c)
    said = {"what": "hospitalier", "item": "la visite", "text": "Lot 1", "apply_now": True}
    assert use(c, "note_on_tender", talk_id, **said)["ok"]
    model.review = {
        "answer": "La visite ne vaut que pour le lot 1.",
        "source": P2,
        "value": {"mandatory": False, "dates": [], "details": "Lot 1", "source": P2},
    }
    queue.drain_reviews()
    (told,) = told_later(c, talk_id)
    assert told["text"].startswith("« Visite » : La visite ne vaut que pour le lot 1. (RC.pdf")
    assert "corrigé" in told["text"]
