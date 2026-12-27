from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


def _default_prompts_dir() -> str:
    """The nearest ``prompts`` folder above this file: the repository root in development,
    ``/app/prompts`` in the image (where PROMPTS_DIR is also set)."""
    here = Path(__file__).resolve()
    for parent in here.parents:
        if (parent / "prompts").is_dir():
            return str(parent / "prompts")
    return str(here.parents[2] / "prompts")


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql+psycopg://pilao:pilao@localhost:5432/pilao"
    redis_url: str = "redis://localhost:6379/0"
    app_secret_key: str = "change-me"
    app_base_url: str = "http://localhost:3000"
    recherche_entreprises_base_url: str = "https://recherche-entreprises.api.gouv.fr"
    # Notices (P3-01, P3-02): fetched every 2 hours by the scheduler, since the last pass
    ted_api_url: str = "https://api.ted.europa.eu"
    ted_import_enabled: bool = True
    boamp_api_url: str = "https://boamp-datadila.opendatasoft.com/api/explore/v2.1"
    # the contracts public buyers signed (« Qui a gagné avant », ADR-096)
    decp_api_url: str = "https://data.economie.gouv.fr/api/explore/v2.1"
    boamp_import_enabled: bool = False  # on once its reader is checked from the server
    tender_import_backfill_days: int = 14  # the first pass looks this far back
    # "s3" (MinIO locally, Scaleway / OVHcloud) or "disk" (single server, ADR-033)
    storage_backend: str = "s3"
    storage_dir: str = "/data/files"
    api_public_url: str = ""  # how browsers reach the API, e.g. https://app.pilao.pro/api
    s3_endpoint: str | None = None  # None = AWS / provider default; MinIO locally
    s3_bucket: str = "pilao-local"
    s3_access_key: str = ""
    s3_secret_key: str = ""
    s3_region: str = "fr-par"
    max_upload_bytes: int = 50 * 1024 * 1024
    # Most DCE carry plans: a larger limit, reached in small parts (ADR-065) that nginx lets
    # through; one request alone stops at ``direct_dce_upload_bytes``.
    max_dce_upload_bytes: int = 1024**3
    direct_dce_upload_bytes: int = 256 * 1024 * 1024
    dce_upload_part_bytes: int = 2 * 1024 * 1024
    org_storage_quota_bytes: int = 5 * 1024**3
    # « Tous les DCE » (ADR-063): the robot stops at this size, or when the server's disk has
    # less than this left (the database is on the same disk).
    dce_library_max_bytes: int = 20 * 1024**3
    dce_library_min_free_bytes: int = 5 * 1024**3
    signed_url_ttl_seconds: int = 300
    clamav_host: str | None = None  # unset = no antivirus (refused in production)
    clamav_port: int = 3310
    # LibreOffice for the PDF export (worker image); empty = PDF export unavailable
    soffice_path: str = "soffice"
    pdf_timeout_seconds: int = 180
    # GDPR (ADR-026): an organization's deletion runs this long after the request (cancellable)
    deletion_grace_days: int = 30
    # LLM models per task (LiteLLM names), fixed after phase 0 (ADR-005). Empty = not configured.
    llm_model_extraction: str = ""
    llm_model_generation: str = ""
    llm_model_scoring: str = ""
    llm_model_vision: str = ""
    llm_model_search: str = ""  # the search on the Internet (ADR-088); empty: the writing model
    # The provider's key (OPENROUTER_API_KEY, server's secrets.env): the fallback when none is
    # set in the administration (lot 5). LiteLLM reads it from the environment as well.
    openrouter_api_key: str = ""
    # OpenRouter's API (catalogue, key check, credit) and the LiteLLM prefix of its models;
    # the browser journey points both at its fake server.
    openrouter_api_url: str = "https://openrouter.ai/api/v1"
    llm_catalogue_prefix: str = "openrouter/"
    ai_monthly_budget_eur_per_org: float = 50.0
    # Added to each call's answer limit: recent models reason (billed, hidden) before answering
    llm_reasoning_tokens: int = 8000
    # The models that always reason first, and may be asked to do it less (« * » allowed): the
    # quick answers of the assistant (ADR-079). Empty: none is asked
    llm_effort_models: str = ""
    # Through OpenRouter: never a provider that stores or trains on requests (privacy policy);
    # zero data retention only, optionally (some models then become unavailable)
    llm_deny_data_collection: bool = True
    llm_zero_data_retention: bool = False
    # Providers bill in US dollars (LiteLLM prices are in USD): costs are stored in euros
    usd_eur_rate: float = 0.86
    # DCE text sent per analysis call (~3.8 chars/token: 300k chars ≈ 80k tokens).
    dce_analysis_max_chars: int = 300_000
    dce_analysis_max_calls: int = 8
    prompts_dir: str = Field(default_factory=lambda: _default_prompts_dir())
    # Embedding model (LiteLLM name, e.g. "openrouter/..."), fixed after phase 0 (ADR-005).
    # Empty = deterministic local HashEmbedder (development and tests only).
    embedding_model: str = ""
    embedding_dim: int = 1024  # changing it needs a migration AND a full re-embedding
    # When the provider reports no cost (OpenRouter embeddings): price per million tokens
    embedding_price_usd_per_million: float = 0.0
    # Secure by default: without an explicit ENVIRONMENT=local|test, production rules apply
    # (real antivirus and embeddings required, Secure cookies).
    environment: str = "production"  # local | test | production

    session_cookie_name: str = "pilao_session"
    session_ttl_hours: int = 24 * 14
    email_verify_ttl_hours: int = 48
    invitation_ttl_hours: int = 24 * 7  # link sent to an invited colleague
    max_users_per_org: int = 25  # guard; the real limit will come with the plans (Q3)
    feedback_email: str = ""  # the team's inbox: every feedback is mailed there at once
    support_email: str = ""  # shown in « Contactez Pilao : … » (suspended account, e-mails)
    password_reset_ttl_minutes: int = 60  # « Mot de passe oublié » link
    # Outgoing e-mail (ADR-032): any SMTP server; empty host = console outside production
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = "Pilao <noreply@pilao.pro>"
    smtp_starttls: bool = True
    smtp_verify_tls: bool = True  # false only for the server's own mail system (local hop)
    feedback_max_per_hour: int = 20
    email_verify_max_per_hour: int = 5  # resend cap per account (anti mail-bombing)
    login_max_failures_per_email: int = 5
    login_max_failures_per_ip: int = 30
    login_window_minutes: int = 15
    login_attempts_retention_days: int = 30  # then purged (privacy policy)
    # Platform administration (ADR-040): its own cookie and a shorter session
    admin_session_cookie_name: str = "pilao_admin_session"
    admin_session_ttl_hours: int = 12
    admin_setup_ttl_minutes: int = 30  # validity of the activation link
    admin_login_max_failures: int = 5  # per e-mail, over login_window_minutes
    admin_audit_retention_days: int = 365
    assistant_retention_days: int = 90  # what was asked to the assistant (ADR-069)
    # The search on the Internet (ADR-088), through OpenRouter's own tool. « exa » works with
    # every model at a known price; « native »: the model maker's own engine
    web_search_engine: Literal["exa", "parallel", "perplexity", "native", "auto"] = "exa"
    web_search_daily_per_org: int = 50
    web_search_usd: float = 0.007  # one search, when the provider reports no cost
    # The assistant's voice (ADR-071), through OpenRouter: the models the administration tries,
    # in order (« * » for any of the catalogue), and the French voices to look for first
    voice_listen_models: str = ""
    voice_speak_models: str = ""
    voice_names: str = ""
    # when the provider reports no cost: the prices of these models
    voice_listen_usd_per_minute: float = 0.004
    voice_speak_usd_per_million_chars: float = 13.0
    # The live conversation (ADR-073): ElevenLabs listens and speaks, Pilao answers. Its key is
    # set in the administration; this one is for a server without it, and the local journey.
    elevenlabs_api_key: str = ""
    elevenlabs_api_url: str = "https://api.elevenlabs.io"
    live_transport: Literal["webrtc", "websocket"] = "webrtc"
    live_speak_model: str = ""  # empty: ElevenLabs' own choice
    live_voice_id: str = ""  # empty: a French voice of the account, else of their library
    live_usd_per_minute: float = 0.08
    # LiveKit, its second choice (ADR-094), set in the administration. The price adds hearing
    # (0.39 $ an hour), speaking (0.05 $ for 1 000 characters) and two people in a room.
    livekit_usd_per_minute: float = 0.03
    livekit_hear_model: str = "scribe_v2_realtime"
    livekit_speak_model: str = "eleven_flash_v2_5"
    voice_api_url: str = "http://localhost:8000"  # where the voice service asks Pilao
    # DCE retrieval (spec « Récupération des DCE »): the robot on PLACE and Atexo platforms
    dce_robot_enabled: bool = True  # the administration's switch wins (dce_robot.enabled)
    dce_robot_allow_private_hosts: bool = False  # tests and the local journey only
    # A company's own mail server (ADR-091) is a public one, on a mail port
    company_mail_allow_private_hosts: bool = False  # tests and the local journey only
    dce_robot_browser_path: str = ""  # empty: the Chromium installed by Playwright
    # DCE e-mail address (ADR-055): a mailbox read over IMAP every 2 minutes; each company
    # has its address dce+CODE@domain. Switched on and its password set in the administration.
    dce_mail_enabled: bool = False
    dce_mail_address: str = "dce@pilao.pro"
    dce_mail_password: str = ""
    dce_mail_imap_host: str = ""  # empty: the domain of the address
    dce_mail_imap_port: int = 993
    dce_mail_verify_tls: bool = True  # false only for the server's own mail system (local hop)
    dce_mail_tls_name: str = ""  # the name on the certificate when the host is a local hop
    dce_mail_server_name: str = ""  # our server's name in Authentication-Results (if known)
    dce_mail_max_bytes: int = 60 * 1024 * 1024  # a bigger e-mail is not read (link instead)
    dce_mail_retention_days: int = 30  # « À classer » kept that long, then removed

    @property
    def search_model(self) -> str:
        return self.llm_model_search or self.llm_model_generation

    @property
    def cookie_secure(self) -> bool:
        return self.environment == "production"

    def production_problems(self) -> list[str]:
        """Settings that must never reach production: the API refuses to start with them."""
        if self.environment != "production":
            return []
        problems = []
        if not self.app_base_url.startswith("https://"):
            problems.append("APP_BASE_URL doit être en https:// (cookies sécurisés).")
        if "pilao:pilao@" in self.database_url or "localhost" in self.database_url:
            problems.append("DATABASE_URL utilise les identifiants ou l'hôte de développement.")
        if self.storage_backend == "disk":
            if not self.api_public_url.startswith("https://"):
                problems.append("API_PUBLIC_URL doit être en https:// (liens de téléchargement).")
            if self.app_secret_key == "change-me" or len(self.app_secret_key) < 32:
                problems.append("APP_SECRET_KEY doit faire au moins 32 caractères aléatoires.")
        elif self.s3_bucket == "pilao-local" or not (self.s3_access_key and self.s3_secret_key):
            problems.append("S3_BUCKET, S3_ACCESS_KEY et S3_SECRET_KEY de production sont requis.")
        if not self.clamav_host:
            problems.append("CLAMAV_HOST est requis (antivirus des fichiers déposés).")
        if not self.embedding_model:
            problems.append("EMBEDDING_MODEL est requis (recherche dans la base documentaire).")
        if self.dce_robot_allow_private_hosts:
            problems.append(
                "DCE_ROBOT_ALLOW_PRIVATE_HOSTS doit rester faux en production "
                "(le robot ne doit jamais joindre le réseau interne)."
            )
        if self.company_mail_allow_private_hosts:
            problems.append(
                "COMPANY_MAIL_ALLOW_PRIVATE_HOSTS doit rester faux en production "
                "(la boîte d'une entreprise ne doit jamais joindre le réseau interne)."
            )
        return problems


@lru_cache
def get_settings() -> Settings:
    return Settings()
