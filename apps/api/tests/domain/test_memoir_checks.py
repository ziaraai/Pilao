from app.domain.memoir_checks import (
    Flag,
    asked_once,
    check_chapter,
    flag_dicts,
    flags_after_edit,
    force_title,
    numbers_in,
    same_doubt,
)

CONTEXT = """Effectif : 12 agents. Autolaveuses : 3. Surface : 2 500 m². Chiffre d'affaires 1 250 000 €.
Exigence CCTP-1 : passage quotidien avant 8h."""


def kinds(flags):  # type: ignore[no-untyped-def]
    return [f.type for f in flags]


def test_title_is_forced_to_the_planned_one() -> None:
    assert force_title("## Un autre titre\n\nTexte.", "2. Méthodologie").startswith(
        "## 2. Méthodologie\n\nTexte."
    )
    assert force_title("Texte sans titre.", "Moyens") == "## Moyens\n\nTexte sans titre."


def test_numbers_are_normalized() -> None:
    assert numbers_in("2 500 m² et 1 250 000 € ou 3,50 €, avant 8h, 15min") == {
        "2500",
        "1250000",
        "3.5",
        "8",
        "15",
    }
    assert numbers_in("exigence CCTP-12, norme ISO9001") == set()  # references and codes in words


def test_numbers_from_the_inputs_are_fine_invented_ones_are_flagged() -> None:
    text = "## Moyens\n\nNous affectons 12 agents et 3 autolaveuses sur 2 500 m². Nous avons 45 salariés."
    flags = check_chapter(text, CONTEXT, [], 400)
    numbers = [f.text for f in flags if f.type == "number"]
    assert len(numbers) == 1 and numbers[0].startswith("45 — absent de vos données")


def test_to_complete_markers_and_commitments() -> None:
    text = (
        "## Qualité\n\nNous garantissons une intervention sous 2 heures. [À COMPLÉTER : nom du chef d'équipe]\n"
        "- Contrôle mensuel."
    )
    flags = check_chapter(text, CONTEXT, ["Réunion trimestrielle avec l'acheteur."], 400)
    assert ("to_complete", "nom du chef d'équipe") in [(f.type, f.text) for f in flags]
    commitments = [f.text for f in flags if f.type == "commitment"]
    assert commitments[0].startswith("Nous garantissons une intervention sous 2 heures")
    assert "Réunion trimestrielle avec l'acheteur." in commitments


def test_numbers_inside_to_complete_markers_are_not_flagged_twice() -> None:
    flags = check_chapter("## X\n\n[À COMPLÉTER : nombre d'agents, ex. 15]", CONTEXT, [], 400)
    assert kinds(flags) == ["to_complete"]


def test_length_warning() -> None:
    long_text = "## X\n\n" + "mot " * 600
    assert "length" in kinds(check_chapter(long_text, CONTEXT, [], 400))
    assert "length" not in kinds(check_chapter("## X\n\n" + "mot " * 400, CONTEXT, [], 400))


def test_an_invented_duration_glued_to_its_unit_is_flagged() -> None:
    flags = check_chapter("## X\n\nNous intervenons en 45min sur site.", CONTEXT, [], 400)
    assert any(f.type == "number" and f.text.startswith("45") for f in flags)


def test_proper_nouns_absent_from_the_inputs_are_flagged() -> None:
    context = CONTEXT + " Client : Ville de Lyon. Produits Ecolab."
    text = (
        "## Moyens\n\nNous travaillons avec Ecolab et la Ville de Lyon. "
        "Notre chef d'équipe Jean Dupont encadre le site, certifié MASE selon le CCTP.\n"
        "- Kärcher fournit les autolaveuses.\n"
        "| Zone | Produit |\n|---|---|\n| Hall | Diversey Taski |\n"
        "Objectif : Zéro réclamation (Voir annexe)."
    )
    flags = [f for f in check_chapter(text, context, [], 400) if f.type == "name"]
    # Known (context), sentence or cell starts, generic words and acronyms are not names.
    assert [(f.term, f.text.split(" — ")[0]) for f in flags] == [
        ("Jean Dupont", "Jean Dupont"),
        ("MASE", "MASE"),
        ("Taski", "Taski"),
    ]
    assert flags[0].text == (
        "Jean Dupont — absent de vos données : Notre chef d'équipe Jean Dupont encadre le site,"
        " certifié MASE selon le CCTP."
    )


def test_each_flag_says_what_to_highlight() -> None:
    text = "## X\n\nNous garantissons un passage sous 2 heures. Nous avons 45 salariés."
    flags = check_chapter(text, CONTEXT, ["Engagement absent du texte"], 400)
    assert [(f.type, f.term) for f in flags] == [
        ("commitment", "Nous garantissons un passage sous 2 heures."),
        ("commitment", None),
        ("number", "45"),
    ]


def test_after_an_edit_the_user_words_are_trusted() -> None:
    previous = [
        {"type": "number", "text": "45 — absent", "term": "45"},
        {"type": "number", "text": "37 — absent", "term": "37"},
        {"type": "name", "text": "Jean Dupont — absent", "term": "Jean Dupont"},
        {"type": "commitment", "text": "Ancien engagement", "term": None},
    ]
    edited = (
        "## X\n\nNous avons 45 salariés et 99 machines. Nous nous engageons à rappeler sous 4 h."
        " [À COMPLÉTER : nom du référent]"
    )
    flags = flags_after_edit(edited, previous, 400)
    assert [(f.type, f.term) for f in flags] == [
        ("to_complete", None),
        ("commitment", "Nous nous engageons à rappeler sous 4 h."),
        ("number", "45"),  # still there: still to check; 37 and Jean Dupont were removed
    ]  # 99 was typed by the user: not flagged


def test_flags_after_edit_keeps_marker_kind() -> None:
    previous: list[dict[str, object]] = [
        {"type": "to_complete", "text": "nombre d'agents", "term": None, "kind": "staff"}
    ]
    flags = flags_after_edit("## T\n\nÉquipe : [À COMPLÉTER : Nombre d’agents].", previous, 0)
    [todo] = [f for f in flags if f.type == "to_complete"]
    assert todo.kind == "staff"
    other = flags_after_edit("## T\n\n[À COMPLÉTER : horaires].", previous, 0)
    assert [f.kind for f in other if f.type == "to_complete"] == [None]


def test_flag_dicts_carry_the_kind() -> None:
    assert flag_dicts([Flag("to_complete", "x", None, "staff")]) == [
        {"type": "to_complete", "text": "x", "term": None, "kind": "staff"}
    ]


DCE = """Lot 15 : nettoyage de mise en service. Marché de 36 mois. La PUI du bâtiment Ouest est livrée
le 19/02/2027. Les sols en PVC (1 240 m²) sont nettoyés en 15 jours. Reprise de 22 agents. Article 7.3.
Visite le 4 janvier 2027."""


def doubts(text: str, tender: str = DCE) -> list[str | None]:
    flags = check_chapter(f"## X\n\n{text}", CONTEXT, [], 0, tender=tender)
    return [f.term for f in flags if f.type in ("number", "name")]


def test_what_the_dce_says_is_not_a_doubt() -> None:
    text = (
        "Pendant les 36 mois du marché, nous nettoyons la PUI, côté Ouest, en 15 jours : le sol"
        " en PVC couvre 1240 m². Nous répondons au lot 15, article 7.3."
    )
    assert doubts(text) == []
    assert set(doubts(text, "")) >= {"36", "PUI", "Ouest", "PVC", "1240", "15"}


def test_the_same_figure_about_something_else_is_still_a_doubt() -> None:
    assert doubts("Nous avons 36 autolaveuses et 15 véhicules.") == ["36", "15"]
    # the staff is the company's own: the DCE never proves it, even with the same words
    assert doubts("Nous affectons 22 agents.") == ["22"]


def test_a_date_of_the_dce_is_known_however_it_is_written() -> None:
    assert doubts("La pharmacie est livrée le 19 février 2027, visite le 04/01/2027.") == []
    assert doubts("Nous commençons le 19/02/2027.") == []
    assert doubts("Nous commençons le 22 février 2027.") == ["22"]


def test_units_written_shorter_are_the_same_measure() -> None:
    assert doubts("Délai : 15 j. Durée : 36 mois.") == []
    assert doubts("Délai : 15 h.") == ["15"]


def test_a_word_is_known_however_the_dce_writes_it() -> None:
    """« P.U.I. », « Sud-Ouest », « Nb de chambres : 36 »: the DCE says it, in its own way."""
    dce = "Local P.U.I. au RDC, sols P.V.C-U, façade SUD-OUEST. Nombre de chambres : 36. 2WC/PMR."
    text = "Nous traitons la PUI, côté Ouest puis Sud Ouest, les sols en PVC et les 36 chambres."
    assert doubts(text, dce) == []
    assert doubts("Nous traitons la façade Sud-Ouest.", dce.replace("-", " ")) == []
    assert doubts("Côté Nord-Ouest, puis côté Sud-Est.", dce) == ["Nord-Ouest", "Sud-Est"]
    assert doubts("Nous avons 36 autolaveuses.", dce) == ["36"]


def flag(kind: str, term: str, sentence: str) -> dict[str, object]:
    text = f"{term} — absent de vos données : {sentence}"
    return {"type": kind, "term": term, "text": text, "kind": None}


def test_the_same_doubt_is_asked_once_in_the_memoir() -> None:
    delta = flag("name", "Delta", "Nous passons par le bâtiment Delta.")
    again = flag("name", "Delta", "Le bâtiment Delta est traité en dernier.")
    months = flag("number", "36", "Sur 36 mois, la même équipe.")
    later = flag("number", "36", "Les 36 mois du marché.")
    agents = flag("number", "36", "Nous affectons 36 agents.")
    todo: dict[str, object] = {"type": "to_complete", "term": None, "text": "le nom", "kind": None}
    asked = asked_once([[delta, months, todo], [again, later, agents, todo], [again]])
    assert asked == [[delta, months, todo], [agents, todo], []]


def test_what_is_right_in_a_chapter_is_right_in_the_others() -> None:
    delta = flag("name", "Delta", "Nous passons par le bâtiment Delta.")
    months = flag("number", "36", "Sur 36 mois, la même équipe.")
    agents = flag("number", "36", "Nous affectons 36 agents.")
    assert same_doubt(delta, flag("name", "Delta", "Autre phrase."))
    assert same_doubt(months, flag("number", "36", "Les 36 mois du marché."))
    assert not same_doubt(months, agents)


def test_a_figure_written_in_words_too_is_known() -> None:
    """« trente-six (36) mois », « 36 (trente-six) mois »: how a CCAP writes a length."""
    for dce in ("Durée de trente-six (36) mois.", "Durée : 36 (trente-six) mois ferme."):
        assert doubts("La même équipe pendant les 36 mois.", dce) == []
        assert doubts("Nous avons 36 autolaveuses.", dce) == ["36"]
    assert doubts("Les 36 chambres.", "Il y a 36 nouvelles chambres.") == []
