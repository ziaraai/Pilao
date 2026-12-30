"""The settings the operator can change from the administration (lot 5, ADR-044).

Each one has a name, a French label, a kind and its server's value, read from ``Settings``
(``infra/server/app.env`` and ``secrets.env``). The value in use is the administration's when
there is one (``platform_settings``), else the server's: see ``app.core.runtime``.
"""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Literal

from app.core.config import Settings

# AI task -> the Settings attribute holding its server model (ADR-005)
TASK_MODELS = {
    "dce_extraction": "llm_model_extraction",
    "memoir_preparation": "llm_model_generation",  # settled before the chapters (ADR-108)
    "memoir_generation": "llm_model_generation",
    "memoir_review": "llm_model_generation",  # better with another model than the writer's
    "memoir_regeneration": "llm_model_generation",  # a new version of one chapter (lot 4)
    "profile_extraction": "llm_model_extraction",
    "tender_scoring": "llm_model_scoring",
    "compliance_reading": "llm_model_vision",
    "marker_fill": "llm_model_generation",  # one sentence completed (ADR-048)
    "passage_change": "llm_model_generation",  # a commented passage of the memoir (ADR-078)
    "price_read": "llm_model_extraction",  # the cells to price in a BPU / DPGF / DQE (ADR-049)
    "point_review": "llm_model_extraction",  # a commented point of the analysis (ADR-068)
    "surface_read": "llm_model_extraction",  # the surfaces to clean in a DCE (ADR-062)
    "quote_import": "llm_model_vision",  # a quote made before, read to be kept (ADR-080)
    "profile_read": "llm_model_vision",  # a plate, a sheet, a CV for the profile (ADR-101)
    "quote_draft": "llm_model_generation",  # a quote's « Prestations comprises » (ADR-052)
    "assistant": "llm_model_generation",  # the written questions to the assistant (ADR-069)
    "web_search": "search_model",  # what is looked for on the Internet (ADR-088)
    "request_read": "llm_model_vision",  # a client's request, with its photos (ADR-095)
    "request_match": "llm_model_extraction",  # a company's own prices for it (ADR-095)
}
# The screen's labels of the tasks (not the AI costs' labels, admin_watch.TASK_LABELS)
MODEL_LABELS = {
    "dce_extraction": "Lecture du DCE",
    "memoir_preparation": "Préparation du mémoire",
    "memoir_generation": "Rédaction du mémoire",
    "memoir_review": "Relecture du mémoire (mieux avec un autre modèle que la rédaction)",
    "memoir_regeneration": "Régénération d'un chapitre",
    "profile_extraction": "Pré-remplissage du profil",
    "tender_scoring": "Note des annonces",
    "compliance_reading": "Lecture des attestations",
    "marker_fill": "Compléter une information",
    "passage_change": "Correction d'un passage du mémoire",
    "price_read": "Lecture des fichiers de prix",
    "point_review": "Relecture d'un point de l'analyse",
    "surface_read": "Lecture des surfaces",
    "quote_import": "Lecture des devis importés",
    "profile_read": "Lecture des plaques, fiches et CV",
    "quote_draft": "Prestations des devis",
    "assistant": "Assistant (questions écrites)",
    "web_search": "Recherche sur Internet",
    "request_read": "Lecture des demandes de clients",
    "request_match": "Devis préparé pour une demande",
}

Kind = Literal["model", "secret", "bool", "int", "email", "voice", "smtp"]


@dataclass(frozen=True)
class SettingDef:
    name: str
    label: str
    kind: Kind
    server: Callable[[Settings], Any]
    task: str | None = None
    minimum: int | None = None
    maximum: int | None = None


def _attr(name: str) -> Callable[[Settings], Any]:
    return lambda s: getattr(s, name)


SETTINGS: tuple[SettingDef, ...] = (
    *(
        SettingDef(f"model.{task}", label, "model", _attr(TASK_MODELS[task]), task=task)
        for task, label in MODEL_LABELS.items()
    ),
    SettingDef("openrouter_api_key", "Clé OpenRouter", "secret", _attr("openrouter_api_key")),
    SettingDef("import.ted_enabled", "Import TED", "bool", _attr("ted_import_enabled")),
    SettingDef("import.boamp_enabled", "Import BOAMP", "bool", _attr("boamp_import_enabled")),
    SettingDef(
        "ai_monthly_budget_eur_per_org",
        "Budget d'IA par entreprise et par mois",
        "int",
        _attr("ai_monthly_budget_eur_per_org"),
        minimum=1,
        maximum=10_000,
    ),
    # The mail server of Pilao's e-mails (ADR-091): {"host", "port", "security", "user",
    # "sender_name", "sender_address"}, kept once a real e-mail left by it
    SettingDef("smtp.server", "Envoi des e-mails : serveur", "smtp", lambda s: None),
    SettingDef("smtp.password", "Envoi des e-mails : mot de passe", "secret", lambda s: ""),
    SettingDef("assistant.fast", "Assistant : réponses rapides", "bool", lambda s: True),
    SettingDef("support_email", "Adresse de support", "email", _attr("support_email")),
    SettingDef("feedback_email", "Adresse des avis des testeurs", "email", _attr("feedback_email")),
    SettingDef(
        "dce_robot.enabled", "Robot de récupération des DCE", "bool", _attr("dce_robot_enabled")
    ),
    # « Tous les DCE » (ADR-063): the trades whose DCE the robot fetches at night
    SettingDef("dce_library.cleaning", "Tous les DCE : robot, Nettoyage", "bool", lambda s: True),
    SettingDef("dce_library.works", "Tous les DCE : robot, BTP", "bool", lambda s: False),
    SettingDef(
        "dce_library.others", "Tous les DCE : robot, Autres métiers", "bool", lambda s: False
    ),
    SettingDef("dce_mail.enabled", "Adresse e-mail des DCE", "bool", _attr("dce_mail_enabled")),
    SettingDef(
        "dce_mail.password",
        "Mot de passe de la boîte des DCE",
        "secret",
        _attr("dce_mail_password"),
    ),
    # The assistant looks on the Internet for what Pilao does not know (ADR-088)
    SettingDef("web_search.enabled", "Recherche sur Internet", "bool", lambda s: True),
    # The assistant's voice (ADR-071): the switch, then the models and the French voice that
    # the operator tried with success ({"listen", "speak", "voice"})
    SettingDef("voice.enabled", "Voix de l'assistant", "bool", lambda s: False),
    SettingDef("voice.setup", "Voix de l'assistant : modèles", "voice", lambda s: None),
    # The live conversation (ADR-073): the switch, ElevenLabs' key, the key Pilao gave them to
    # ask their questions, then what the trial made there ({"agent", "secret", "voice", …})
    SettingDef("live.enabled", "Conversation en temps réel", "bool", lambda s: False),
    SettingDef("live.key", "Clé ElevenLabs", "secret", _attr("elevenlabs_api_key")),
    SettingDef("live.answers_key", "Clé des questions d'ElevenLabs", "secret", lambda s: ""),
    SettingDef("live.setup", "Conversation en temps réel : agent", "voice", lambda s: None),
    # LiveKit, the second choice (ADR-094): the switch, the project ({"url", "key", "tried"}) and
    # its secret
    SettingDef("livekit.enabled", "Conversation par LiveKit", "bool", lambda s: False),
    SettingDef("livekit.server", "LiveKit : projet", "voice", lambda s: None),
    SettingDef("livekit.secret", "LiveKit : secret", "secret", lambda s: ""),
    # The marketplace (ADR-095): the page of the requests open to everyone, private people
    # included or not. Closed, it opens from the administration's private address only.
    SettingDef("requests.open", "Demandes de clients : page publique", "bool", lambda s: False),
    SettingDef(
        "requests.individuals", "Demandes de clients : particuliers", "bool", lambda s: False
    ),
)
BY_NAME: dict[str, SettingDef] = {s.name: s for s in SETTINGS}
ASSISTANT_FAST = "assistant.fast"  # it reasons less before it answers (ADR-079)
GENERAL = (
    "ai_monthly_budget_eur_per_org",
    ASSISTANT_FAST,
    "support_email",
    "feedback_email",
)
IMPORTS = {"ted": "import.ted_enabled", "boamp": "import.boamp_enabled"}
DCE_ROBOT = "dce_robot.enabled"
DCE_LIBRARY = "dce_library."  # + a trade of domain.dce_library
DCE_MAIL = "dce_mail.enabled"
DCE_MAIL_PASSWORD = "dce_mail.password"
WEB_SEARCH = "web_search.enabled"
VOICE = "voice.enabled"
VOICE_SETUP = "voice.setup"
LIVE = "live.enabled"
LIVE_KEY = "live.key"
LIVE_ANSWERS_KEY = "live.answers_key"
LIVE_SETUP = "live.setup"
LIVEKIT = "livekit.enabled"
LIVEKIT_SERVER = "livekit.server"
LIVEKIT_SECRET = "livekit.secret"
REQUESTS = "requests.open"
REQUESTS_INDIVIDUALS = "requests.individuals"
