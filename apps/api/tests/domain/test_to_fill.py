"""The rules of the step « À remplir » (ADR-100): what a DCE asks, which question a marker of the
memoir repeats, the promises to confirm, a person said in a few words."""

import pytest

from app.domain.to_fill import (
    QUESTIONS,
    Asked,
    PersonSaid,
    asked_by,
    change_promise,
    kept_elsewhere,
    noisy,
    person_said,
    promise_in,
    question_of,
    swap,
    this_tender_only,
)


@pytest.mark.parametrize(
    ("text", "key"),
    [
        ("Un agent au moins est sauveteur secouriste du travail.", "training:sst"),
        ("Présence d'un SST par équipe", "training:sst"),
        ("Les conducteurs de nacelle sont titulaires du CACES R486.", "training:caces"),
        ("Le personnel est formé au travail en hauteur.", "training:height"),
        ("Habilitation électrique BS exigée pour les relampages", "training:electrical"),
        ("Les produits utilisés portent un écolabel.", "products"),
        ("Le niveau sonore des machines reste sous 70 dB.", "noise"),
        ("Une astreinte est joignable le week-end.", "on_call"),
        ("Intervention d'urgence sous deux heures", "on_call"),
        ("Un contrôle contradictoire de la qualité a lieu chaque mois.", "quality"),
        ("5 % des heures sont réservées à l'insertion professionnelle.", "insertion"),
        ("Le titulaire dispose d'une agence à proximité du site.", "local_team"),
        ("Les déchets sont triés dans les bacs de l'établissement.", "commitment:waste"),
        ("Le titulaire envoie du renfort en cas d'épidémie.", "commitment:reinforcement"),
    ],
)
def test_what_the_dce_asks(text: str, key: str) -> None:
    assert key in asked_by([Asked(text, "CCTP.pdf", 4)])


@pytest.mark.parametrize(
    "text",
    [
        "Nettoyage quotidien des sanitaires",
        "Le chantier dure trois ans.",  # not « SST » nor « CACES »
        "Isolation phonique des bureaux de l'accueil",
        "Contrôle d'accès par badge",
        "Le mandataire judiciaire est informé de la reproduction des clés",
    ],
)
def test_nothing_is_asked_by_another_subject(text: str) -> None:
    assert asked_by([Asked(text, "CCTP.pdf", 1)]) == {}


def test_the_first_sentence_that_asks_is_kept_with_its_page() -> None:
    first, second = Asked("Un SST par équipe", "CCTP.pdf", 4), Asked("SST à jour", "RC.pdf", 9)
    assert asked_by([Asked("Balayage", "CCTP.pdf", 2), first, second])["training:sst"] == first


@pytest.mark.parametrize(
    ("marker", "key"),
    [
        ("nom et expérience du responsable de chantier", "site_manager"),
        ("nom du responsable de site", "site_manager"),
        ("nom du suppléant", "deputy"),
        ("suppléant du responsable en cas d'absence", "deputy"),
        ("nombre d'agents affectés au site", "agents"),
        ("effectif affecté à ce marché", "agents"),
        ("délai de reprise d'une prestation non conforme", "commitment:rework"),
        ("délai de remplacement d'un agent absent", "commitment:replacement"),
        ("numéro et horaires d'astreinte", "on_call"),
    ],
)
def test_a_marker_that_repeats_a_question(marker: str, key: str) -> None:
    assert question_of(marker) == key


@pytest.mark.parametrize(
    "marker",
    [
        "téléphone du responsable de chantier",  # narrower: a number is asked
        "nom du responsable qualité",
        "nombre d'agents formés au tri des déchets",
        "nombre d'agents affectés par bâtiment",
        "reprise du personnel en place",
        "marque de l'autolaveuse",
        "date de démarrage",
    ],
)
def test_a_marker_with_its_own_question(marker: str) -> None:
    assert question_of(marker) is None


@pytest.mark.parametrize(
    ("sentence", "found"),
    [
        ("Toute prestation non conforme est reprise sous 24 heures.", ("rework", "24 heures")),
        ("Un agent absent est remplacé dans un délai de 4 h.", ("replacement", "4 h")),
        ("Nous envoyons du renfort sous 2 jours.", ("reinforcement", "2 jours")),
        ("Nous garantissons que 80 % des déchets sont triés.", ("waste", "80 %")),
        ("Nos machines ne dépassent pas 68 dB(A).", ("noise", "68 dB(A)")),
    ],
)
def test_a_usual_promise_found_in_the_memoir(sentence: str, found: tuple[str, str]) -> None:
    assert promise_in(sentence) == found


@pytest.mark.parametrize(
    "sentence",
    [
        "Nous répondons à vos appels sous 2 heures.",  # not one of the usual ones
        "Reprise sous 24 heures, puis contrôle sous 48 heures.",  # which figure?
        "Un agent absent est remplacé sans délai.",  # no figure
        "La reprise du personnel est faite sous 15 jours.",  # another subject
    ],
)
def test_a_promise_that_is_not_filed_by_itself(sentence: str) -> None:
    assert promise_in(sentence) is None


@pytest.mark.parametrize(
    ("text", "said"),
    [
        (
            "Paul Girard, chef d'équipe, 6 ans d'expérience",
            PersonSaid("Paul Girard", "chef d'équipe", 6, None),
        ),
        (
            "Mme Claire Morel, responsable de secteur, 14 ans d'expérience dont 9 dans l'entreprise",
            PersonSaid("Claire Morel", "responsable de secteur", 14, 9),
        ),
        ("Paul Girard", PersonSaid("Paul Girard", None, None, None)),
        ("M. Diallo (chef d'équipe)", PersonSaid("Diallo", "chef d'équipe", None, None)),
    ],
)
def test_a_person_said_in_a_few_words(text: str, said: PersonSaid) -> None:
    assert person_said(text) == said


def test_an_answer_changed_where_it_was_written() -> None:
    text = "Nous affectons 4 agents.\n\nLes 4 agents, puis 14 agents en renfort."
    assert swap(text, "4 agents", "6 agents", 2) == (
        "Nous affectons 6 agents.\n\nLes 6 agents, puis 14 agents en renfort."
    )
    # written once by Pilao, there twice today: the text was changed by hand, nothing is guessed
    assert swap(text, "4 agents", "6 agents", 1) is None
    assert swap("Le chapitre a été réécrit.", "4 agents", "6 agents", 1) is None


def test_a_promise_changed_in_the_sentences_that_make_it() -> None:
    text = (
        "Une prestation mal faite est reprise sous 24 h. Un agent absent est remplacé sous 24 h.\n"
        "- Reprise sous 24 heures\n- Réponse sous 24 heures"
    )
    changed = change_promise(text, "rework", "24 heures", "12 heures")
    assert changed == (
        "Une prestation mal faite est reprise sous 12 heures. Un agent absent est remplacé sous "
        "24 h.\n- Reprise sous 12 heures\n- Réponse sous 24 heures"
    )
    assert change_promise(text, "waste", "80 %", "90 %") == text


def test_where_an_answer_is_kept() -> None:
    assert kept_elsewhere("commitment:rework") == "Profil, engagements"
    assert kept_elsewhere("deputy") == "Profil, encadrement"
    assert kept_elsewhere("on_call") == "Profil, autres informations"
    assert kept_elsewhere("agents") is None  # for this market only


def test_every_question_explains_itself() -> None:
    for key, q in QUESTIONS.items():
        assert q.label and q.help.endswith((".", "?")), key


def test_only_what_makes_a_noise_is_asked_its_level() -> None:
    assert noisy("Autolaveuse Nilfisk") and noisy("Aspirateur dorsal") and noisy("Monobrosse")
    assert not noisy("Chariot de ménage") and not noisy("Échafaudage")


def test_what_is_worth_for_this_tender_only() -> None:
    assert this_tender_only("date de démarrage") and this_tender_only("accès au site")
    assert not this_tender_only("véhicules") and not this_tender_only(
        "procédure de gestion des clés"
    )
