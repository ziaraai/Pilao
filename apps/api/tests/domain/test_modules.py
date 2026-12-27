"""The registry of modules (lot 3, spec §2, §5.1)."""

from app.db.models import Organization
from app.modules import BY_KEY, DEFAULT_MODULES, MODULES, active_modules, has_module


def test_registry() -> None:
    keys = [m.key for m in MODULES]
    assert keys == ["veille", "reponse", "crm", "demandes", "assistant"]
    assert len(set(keys)) == len(keys)
    assert DEFAULT_MODULES == ("veille", "reponse")
    assert BY_KEY["veille"].name == "Veille des annonces"
    assert BY_KEY["reponse"].name == "Réponse aux appels d'offres"
    assert BY_KEY["veille"].nav == ("Annonces",)
    assert BY_KEY["reponse"].nav == ("Dossiers", "Coffre-fort", "Base documentaire")


def test_unknown_key_ignored() -> None:
    org = Organization(siren="1", siret="1", name="x", modules=["reponse", "stock", "veille"])
    assert active_modules(org) == ["veille", "reponse"]
    assert has_module(org, "reponse") and not has_module(org, "stock")
    assert active_modules(Organization(siren="1", siret="1", name="x", modules=[])) == []


def test_paid_actions() -> None:
    from app.modules import ACTION_BY_KEY, PAID_ACTIONS

    assert [(a.key, a.name, a.default_credits, a.ai_task) for a in PAID_ACTIONS] == [
        ("dce_analysis", "Analyse du DCE", 2, "dce_extraction"),
        ("memoir_generation", "Rédaction du mémoire", 5, "memoir_generation"),
        ("chapter_regeneration", "Régénérer un chapitre", 1, "memoir_regeneration"),
        ("profile_prefill", "Pré-remplir le profil depuis vos documents", 1, "profile_extraction"),
        ("profile_read", "Lire une plaque, une fiche ou un CV", 0, "profile_read"),
        ("point_review", "Relire un point de l'analyse", 1, "point_review"),
        ("marker_fill", "Compléter une information", 0, "marker_fill"),
        ("passage_change", "Corriger un passage du mémoire", 0, "passage_change"),
        ("price_read", "Lire un fichier de prix", 1, "price_read"),
        ("surface_read", "Lire les surfaces", 1, "surface_read"),
        ("quote_draft", "Préparer un devis", 1, "quote_draft"),
        ("quote_import", "Lire un devis importé", 1, "quote_import"),
    ]
    assert set(ACTION_BY_KEY) == {a.key for a in PAID_ACTIONS}


def test_marker_fill_is_a_free_paid_action() -> None:
    from app.domain.admin_watch import TASK_LABELS
    from app.modules import ACTION_BY_KEY, MODULE_OF_ACTION
    from app.platform_settings import MODEL_LABELS, SETTINGS, TASK_MODELS
    from app.services.credits import REFUNDED_JOBS

    assert ACTION_BY_KEY["marker_fill"].default_credits == 0
    assert MODULE_OF_ACTION["marker_fill"] == "reponse"
    assert TASK_MODELS["marker_fill"] == "llm_model_generation"
    assert MODEL_LABELS["marker_fill"] == "Compléter une information"
    assert "model.marker_fill" in {s.name for s in SETTINGS}
    assert TASK_LABELS["marker_fill"] == "Complétion d'une information"
    assert REFUNDED_JOBS["fill_marker"] == (
        "marker_fill",
        "Remboursé : la complétion n'a pas abouti.",
    )


def test_the_reading_of_a_sheet_is_free_and_wired_everywhere() -> None:
    from app.domain.admin_watch import JOB_LABELS, TASK_LABELS
    from app.domain.ai_catalogue import NEEDS_IMAGES
    from app.modules import ACTION_BY_KEY, MODULE_OF_ACTION
    from app.platform_settings import MODEL_LABELS, TASK_MODELS
    from app.services.credits import REFUNDED_JOBS

    assert ACTION_BY_KEY["profile_read"].default_credits == 0
    assert MODULE_OF_ACTION["profile_read"] == "reponse"
    assert TASK_MODELS["profile_read"] == "llm_model_vision"  # the photo of a plate
    assert "profile_read" in NEEDS_IMAGES
    assert MODEL_LABELS["profile_read"] == "Lecture des plaques, fiches et CV"
    assert TASK_LABELS["profile_read"] == "Lecture d'une fiche pour le profil"
    assert JOB_LABELS["read_sheet"] == "Lecture d'une fiche pour le profil"
    assert REFUNDED_JOBS["read_sheet"] == (
        "profile_read",
        "Remboursé : la lecture de la fiche n'a pas abouti.",
    )


def test_quote_import_is_wired_everywhere() -> None:
    from app.domain.admin_watch import JOB_LABELS, TASK_LABELS
    from app.domain.ai_catalogue import NEEDS_IMAGES
    from app.modules import MODULE_OF_ACTION
    from app.platform_settings import MODEL_LABELS, TASK_MODELS
    from app.services.credits import REFUNDED_JOBS

    assert MODULE_OF_ACTION["quote_import"] == "crm"
    assert TASK_MODELS["quote_import"] == "llm_model_vision"  # a photo of a paper quote
    assert "quote_import" in NEEDS_IMAGES
    assert MODEL_LABELS["quote_import"] == "Lecture des devis importés"
    assert TASK_LABELS["quote_import"] == "Lecture d'un devis importé"
    assert JOB_LABELS["import_quote"] == "Lecture d'un devis importé"
    assert REFUNDED_JOBS["import_quote"] == (
        "quote_import",
        "Remboursé : la lecture du devis n'a pas abouti.",
    )


def test_surface_read_is_wired_everywhere() -> None:
    from app.domain.admin_watch import JOB_LABELS, TASK_LABELS
    from app.modules import MODULE_OF_ACTION
    from app.platform_settings import MODEL_LABELS, TASK_MODELS
    from app.services.credits import REFUNDED_JOBS

    assert MODULE_OF_ACTION["surface_read"] == "reponse"
    assert TASK_MODELS["surface_read"] == "llm_model_extraction"
    assert MODEL_LABELS["surface_read"] == "Lecture des surfaces"
    assert TASK_LABELS["surface_read"] == "Lecture des surfaces"
    assert JOB_LABELS["read_surfaces"] == "Lecture des surfaces"
    assert REFUNDED_JOBS["read_surfaces"] == (
        "surface_read",
        "Remboursé : la lecture des surfaces n'a pas abouti.",
    )


def test_the_crm_is_a_module_with_one_paid_action() -> None:
    crm = BY_KEY["crm"]
    assert crm.name == "CRM"
    assert [a.key for a in crm.actions] == ["quote_import"]  # its other pages cost nothing
    assert DEFAULT_MODULES == ("veille", "reponse")  # never given by default


def test_the_crm_menu_has_the_logistics() -> None:
    assert BY_KEY["crm"].nav == (
        "Tableau de bord",
        "Planning",
        "Clients",
        "Devis",
        "Contrats",
        "Chantiers",
        "À emporter",
        "Stock",
        "Commandes",
        "Factures",
        "Statistiques",
        "Équipe",
    )
