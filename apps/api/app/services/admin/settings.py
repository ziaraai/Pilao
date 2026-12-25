"""Platform settings from the administration (lot 5, ADR-044): AI models, the OpenRouter key,
the notice imports and the general settings. Every change is journaled; the value in use is
read through ``app.core.runtime``, invalidated after each write."""

import logging
import threading
import time
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

from pydantic import EmailStr, TypeAdapter, ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.ai import llm, web_search
from app.ai.openrouter import CatalogueModel, KeyRefused, OpenRouter, OpenRouterUnavailable
from app.core import crypto, runtime
from app.core.admin_deps import AdminContext
from app.core.config import get_settings
from app.core.errors import ApiError
from app.db.models import (
    AiCall,
    DceFetch,
    InboundMail,
    PlatformAdmin,
    PlatformSetting,
    TenderImport,
)
from app.domain.admin_watch import WatchItem
from app.domain.ai_catalogue import NEEDS_IMAGES, eur_per_million, usable
from app.integrations.imap_mailbox import MailboxError, Opener
from app.platform_settings import (
    BY_NAME,
    DCE_MAIL,
    DCE_MAIL_PASSWORD,
    DCE_ROBOT,
    GENERAL,
    IMPORTS,
    MODEL_LABELS,
    WEB_SEARCH,
)
from app.schemas.admin import (
    ApiKeyOut,
    CatalogueModelOut,
    CreditOut,
    DceMailSettingOut,
    DceMailTestOut,
    DceRobotSettingOut,
    GeneralSettingOut,
    ImportSettingOut,
    LastPassOut,
    LiveSettingOut,
    ModelSettingOut,
    SettingsOut,
    SmtpOut,
    VoiceSettingOut,
    WebPageOut,
    WebSearchOut,
    WebSearchTestOut,
)
from app.services.admin import audit
from app.services.admin import auth as admin_auth
from app.workers.queue import TENDER_JOB_TIMEOUT_SECONDS, JobQueue

logger = logging.getLogger("pilao.admin.settings")
_EMAIL: TypeAdapter[str] = TypeAdapter(EmailStr)

CATALOGUE_TTL_SECONDS = 3600
WEB_TRIAL = "adresse et téléphone de la mairie de Saint-Étienne"  # public, easy to check
KEY = runtime.KEY

_cache_lock = threading.Lock()
_cache: tuple[float, list[CatalogueModel]] | None = None


def clear_catalogue_cache() -> None:
    global _cache
    with _cache_lock:
        _cache = None


def cached_catalogue() -> list[CatalogueModel] | None:
    """The catalogue read less than an hour ago, without asking OpenRouter."""
    with _cache_lock:
        if _cache is not None and time.monotonic() - _cache[0] < CATALOGUE_TTL_SECONDS:
            return _cache[1]
    return None


def read_catalogue(client: OpenRouter) -> list[CatalogueModel]:
    """Raises ``OpenRouterUnavailable``."""
    global _cache
    known = cached_catalogue()
    if known is not None:
        return known
    models = client.models()
    with _cache_lock:
        _cache = (time.monotonic(), models)
    return models


def _catalogue_or_503(client: OpenRouter) -> list[CatalogueModel]:
    try:
        return read_catalogue(client)
    except OpenRouterUnavailable:
        raise ApiError(
            503,
            "catalogue_unavailable",
            "Catalogue OpenRouter indisponible, réessayez dans un moment.",
        ) from None


def _task_or_404(task: str) -> str:
    if task not in MODEL_LABELS:
        raise ApiError(404, "unknown_task", "Tâche inconnue.")
    return task


def _usable_for(models: list[CatalogueModel], task: str) -> list[CatalogueModel]:
    found = [m for m in models if usable(m, needs_images=task in NEEDS_IMAGES)]
    return sorted(found, key=lambda m: (m.name.casefold(), m.id))


def catalogue_id(model: str) -> str:
    """The catalogue identifier of a LiteLLM model name (``openrouter/acme/x`` → ``acme/x``)."""
    prefix = get_settings().llm_catalogue_prefix
    return model[len(prefix) :] if prefix and model.startswith(prefix) else model


def catalogue(client: OpenRouter, task: str) -> list[CatalogueModelOut]:
    _task_or_404(task)
    rate = get_settings().usd_eur_rate
    return [
        CatalogueModelOut(
            id=m.id,
            name=m.name,
            price_in_eur=eur_per_million(m.prompt_usd, rate),
            price_out_eur=eur_per_million(m.completion_usd, rate),
            context_length=m.context_length,
        )
        for m in _usable_for(_catalogue_or_503(client), task)
    ]


# ---------- the screen ---------------------------------------------------------------------


def _costs(db: Session, now: datetime) -> dict[str, tuple[float, int]]:
    rows = db.execute(
        select(AiCall.task, func.coalesce(func.sum(AiCall.cost_eur), 0), func.count())
        .where(AiCall.created_at >= now - timedelta(days=30))
        .group_by(AiCall.task)
    )
    return {task: (float(cost), int(n)) for task, cost, n in rows}


def _updated_at(name: str) -> datetime | None:
    found = runtime.snapshot().updated.get(name)
    return found[0] if found else None


def model_out(
    task: str, by_id: dict[str, CatalogueModel] | None, costs: dict[str, tuple[float, int]]
) -> ModelSettingOut:
    name = f"model.{task}"
    model = runtime.model_for_task(task)
    entry = by_id.get(catalogue_id(model)) if by_id is not None and model else None
    rate = get_settings().usd_eur_rate
    cost, calls = costs.get(task, (0.0, 0))
    return ModelSettingOut(
        task=task,
        label=MODEL_LABELS[task],
        model=model,
        model_name=entry.name if entry else None,
        source=runtime.source(name),
        server_model=str(BY_NAME[name].server(get_settings()) or ""),
        price_in_eur=eur_per_million(entry.prompt_usd, rate) if entry else None,
        price_out_eur=eur_per_million(entry.completion_usd, rate) if entry else None,
        in_catalogue=None if by_id is None or not model else entry is not None,
        cost_30d_eur=round(cost, 4),
        calls_30d=calls,
        updated_at=_updated_at(name),
    )


def api_key_out(client: OpenRouter) -> ApiKeyOut:
    snap = runtime.snapshot()
    server = get_settings().openrouter_api_key
    if snap.key:
        source, last4 = "admin", snap.key_last4
    elif server:
        source, last4 = "server", server[-4:]
    else:
        source, last4 = "none", None
    credit = None
    key = runtime.api_key()
    if key:
        try:
            c = client.credit(key)
            credit = CreditOut(total_usd=c.total_usd, used_usd=c.used_usd)
        except (OpenRouterUnavailable, KeyRefused):
            credit = None  # « Crédit indisponible »
    return ApiKeyOut(
        source=source,
        last4=last4,
        updated_at=_updated_at(KEY) if source == "admin" else None,
        unreadable=snap.key_unreadable,
        server_key=bool(server),
        credit=credit,
    )


def imports_out(db: Session) -> list[ImportSettingOut]:
    out = []
    for source, name in IMPORTS.items():
        last = db.scalars(
            select(TenderImport)
            .where(TenderImport.source == source)
            .order_by(TenderImport.created_at.desc())
            .limit(1)
        ).first()
        out.append(
            ImportSettingOut(
                source=source,
                label=BY_NAME[name].label,
                enabled=bool(runtime.effective(name)),
                origin=runtime.source(name),
                last=(
                    LastPassOut(
                        started_at=last.created_at,
                        status=last.status,
                        created=last.created,
                        updated=last.updated,
                        error=last.error,
                    )
                    if last
                    else None
                ),
            )
        )
    return out


def dce_robot_out(db: Session) -> DceRobotSettingOut:
    """The robot's switch, and its retrievals and checks over 24 hours (every company)."""
    since = datetime.now(UTC) - timedelta(days=1)
    done, failed = db.execute(
        select(
            func.count().filter(DceFetch.status == "done"),
            func.count().filter(DceFetch.status == "error"),
        ).where(DceFetch.created_at >= since)
    ).one()
    return DceRobotSettingOut(
        enabled=bool(runtime.effective(DCE_ROBOT)),
        origin=runtime.source(DCE_ROBOT),
        server_value=bool(BY_NAME[DCE_ROBOT].server(get_settings())),
        succeeded_24h=int(done),
        failed_24h=int(failed),
    )


def set_dce_robot(
    db: Session, admin: PlatformAdmin, enabled: bool, ip: str | None
) -> DceRobotSettingOut:
    before = bool(runtime.effective(DCE_ROBOT))
    store(db, DCE_ROBOT, admin, value=enabled)
    meta = {"setting": DCE_ROBOT, "label": BY_NAME[DCE_ROBOT].label, "from": before, "to": enabled}
    audit.record(db, "setting_changed", admin=admin, ip=ip, meta=meta)
    done(db)
    return dce_robot_out(db)


def reset_dce_robot(db: Session, admin: PlatformAdmin, ip: str | None) -> None:
    reset(db, admin, DCE_ROBOT, ip)


def dce_mail_out(db: Session) -> DceMailSettingOut:
    """The DCE mailbox (ADR-055) and its last day, every company."""
    since = datetime.now(UTC) - timedelta(days=1)
    received = db.scalar(select(func.count()).where(InboundMail.created_at >= since)) or 0
    to_sort = db.scalar(select(func.count()).where(InboundMail.status == "to_sort")) or 0
    if runtime.source(DCE_MAIL_PASSWORD) == "admin" and DCE_MAIL_PASSWORD in (
        runtime.snapshot().secrets
    ):
        password: Literal["admin", "server", "none"] = "admin"
    elif get_settings().dce_mail_password:
        password = "server"
    else:
        password = "none"
    return DceMailSettingOut(
        enabled=bool(runtime.effective(DCE_MAIL)),
        origin=runtime.source(DCE_MAIL),
        address=get_settings().dce_mail_address,
        password_source=password,
        received_24h=int(received),
        to_sort=int(to_sort),
    )


def set_dce_mail(
    db: Session, admin: PlatformAdmin, enabled: bool, ip: str | None
) -> DceMailSettingOut:
    if enabled and not runtime.secret(DCE_MAIL_PASSWORD):
        raise ApiError(409, "no_password", "Enregistrez d'abord le mot de passe de la boîte.")
    before = bool(runtime.effective(DCE_MAIL))
    store(db, DCE_MAIL, admin, value=enabled)
    meta = {"setting": DCE_MAIL, "label": BY_NAME[DCE_MAIL].label, "from": before, "to": enabled}
    audit.record(db, "setting_changed", admin=admin, ip=ip, meta=meta)
    done(db)
    return dce_mail_out(db)


def set_dce_mail_password(
    db: Session, ctx: AdminContext, opener: Opener, password: str, code: str, ip: str | None
) -> DceMailSettingOut:
    """Tried on the mailbox first, then the authenticator code asked again (whoever sets it
    receives every company's DCE), then stored encrypted. Never shown again, not even in part."""
    try:
        opener(password).close()
    except MailboxError as exc:
        raise ApiError(422, "mailbox_refused", str(exc)) from None
    admin_auth.confirm_code(db, ctx.admin, ctx.session, code, ip)  # 400 « Code incorrect. »
    secret = crypto.encrypt(password, DCE_MAIL_PASSWORD)
    store(db, DCE_MAIL_PASSWORD, ctx.admin, secret=secret)
    audit.record(db, "dce_mail_password_replaced", admin=ctx.admin, ip=ip, meta={})
    done(db)
    return dce_mail_out(db)


def reset_dce_mail_password(db: Session, admin: PlatformAdmin, ip: str | None) -> None:
    row = db.get(PlatformSetting, DCE_MAIL_PASSWORD)
    if row is None:
        return
    db.delete(row)
    audit.record(db, "dce_mail_password_reset", admin=admin, ip=ip, meta={})
    done(db)


def try_dce_mail(opener: Opener) -> DceMailTestOut:
    """« Tester la connexion »: the mailbox opened with the password in use."""
    if not runtime.secret(DCE_MAIL_PASSWORD):
        error = "Le mot de passe de la boîte n'est pas enregistré."
        return DceMailTestOut(ok=False, waiting=0, flagged=0, error=error)
    try:
        box = opener()
    except MailboxError as exc:
        return DceMailTestOut(ok=False, waiting=0, flagged=0, error=str(exc))
    try:
        waiting = box.waiting()
    finally:
        box.close()
    flagged = sum(1 for w in waiting if w.flagged)
    return DceMailTestOut(ok=True, waiting=len(waiting) - flagged, flagged=flagged, error=None)


def web_search_out() -> WebSearchOut:
    return WebSearchOut(enabled=bool(runtime.effective(WEB_SEARCH)))


def set_web_search(
    db: Session, admin: PlatformAdmin, enabled: bool, ip: str | None
) -> WebSearchOut:
    before = bool(runtime.effective(WEB_SEARCH))
    store(db, WEB_SEARCH, admin, value=enabled)
    label = BY_NAME[WEB_SEARCH].label
    meta = {"setting": WEB_SEARCH, "label": label, "from": before, "to": enabled}
    audit.record(db, "setting_changed", admin=admin, ip=ip, meta=meta)
    done(db)
    return web_search_out()


def trial(db: Session, model: str) -> web_search.Found:
    """One real search. Raises ``LlmError`` with the reason when nothing usable comes back."""
    found = web_search.trial(db, model, WEB_TRIAL)
    if not found.text:
        raise llm.LlmError("le modèle a répondu, mais aucune page n'a été trouvée")
    return found


def try_web_search(db: Session) -> WebSearchTestOut:
    def out(error: str | None, found: web_search.Found | None = None) -> WebSearchTestOut:
        return WebSearchTestOut(
            ok=error is None,
            question=WEB_TRIAL,
            text=found.text if found else "",
            sites=[WebPageOut(title=p.title, url=p.url) for p in found.sites] if found else [],
            cost_eur=round(found.euros, 5) if found else 0,
            error=error,
        )

    if not runtime.api_key():
        return out("Enregistrez d'abord la clé OpenRouter.")
    try:
        return out(None, trial(db, llm.model_for(web_search.TASK)))
    except llm.LlmError as exc:
        return out(f"La recherche n'a pas répondu : {exc}")


def general_out(name: str) -> GeneralSettingOut:
    d = BY_NAME[name]
    return GeneralSettingOut(
        name=name,
        label=d.label,
        kind=d.kind,
        value=runtime.effective(name),
        server_value=d.server(get_settings()),
        source=runtime.source(name),
    )


def state(
    db: Session,
    client: OpenRouter,
    voice: VoiceSettingOut,
    live: LiveSettingOut,
    smtp: SmtpOut,
) -> SettingsOut:
    try:
        by_id: dict[str, CatalogueModel] | None = {m.id: m for m in read_catalogue(client)}
    except OpenRouterUnavailable:
        by_id = None  # prices and « retiré du catalogue » unknown, the rest is shown
    costs = _costs(db, datetime.now(UTC))
    return SettingsOut(
        models=[model_out(task, by_id, costs) for task in MODEL_LABELS],
        embedding_model=get_settings().embedding_model,
        api_key=api_key_out(client),
        imports=imports_out(db),
        general=[general_out(name) for name in GENERAL],
        dce_robot=dce_robot_out(db),
        dce_mail=dce_mail_out(db),
        smtp=smtp,
        web_search=web_search_out(),
        voice=voice,
        live=live,
    )


# ---------- writes -------------------------------------------------------------------------


def store(
    db: Session,
    name: str,
    admin: PlatformAdmin,
    *,
    value: Any = None,
    secret: str | None = None,
    last4: str | None = None,
) -> None:
    row = db.get(PlatformSetting, name)
    if row is None:
        row = PlatformSetting(key=name)
        db.add(row)
    row.value, row.secret, row.secret_last4 = value, secret, last4
    row.updated_at, row.updated_by = datetime.now(UTC), admin.id


def done(db: Session) -> None:
    db.commit()
    runtime.invalidate()  # this process sees it at once; the others within 30 seconds


def set_model(
    db: Session, admin: PlatformAdmin, client: OpenRouter, task: str, model_id: str, ip: str | None
) -> ModelSettingOut:
    _task_or_404(task)
    models = _catalogue_or_503(client)
    entry = next((m for m in _usable_for(models, task) if m.id == model_id), None)
    if entry is None:
        raise ApiError(422, "model_unfit", "Ce modèle ne convient pas à cette tâche.")
    model = f"{get_settings().llm_catalogue_prefix}{entry.id}"
    try:
        if task == web_search.TASK:
            trial(db, model)  # it must search, not only answer
        else:
            llm.probe(db, model)
    except llm.LlmError as exc:
        raise ApiError(
            422, "model_trial_failed", f"Le modèle n'a pas répondu correctement : {exc}."
        ) from None
    name = f"model.{task}"
    before = runtime.model_for_task(task)
    store(db, name, admin, value=model)
    meta = {"setting": name, "label": MODEL_LABELS[task], "from": before, "to": model}
    audit.record(db, "setting_changed", admin=admin, ip=ip, meta=meta)
    done(db)
    return model_out(task, {m.id: m for m in models}, _costs(db, datetime.now(UTC)))


def reset(db: Session, admin: PlatformAdmin, name: str, ip: str | None) -> None:
    """Back to the server's value; refused when the server has none for a model."""
    d = BY_NAME[name]
    row = db.get(PlatformSetting, name)
    if row is None:
        return  # already the server's value
    server = d.server(get_settings())
    if d.kind == "model" and not server:
        raise ApiError(409, "no_server_value", "Le serveur n'a pas de valeur pour ce réglage.")
    before = runtime.effective(name)
    db.delete(row)
    meta = {"setting": name, "label": d.label, "from": before, "to": server}
    audit.record(db, "setting_reset", admin=admin, ip=ip, meta=meta)
    done(db)


def reset_model(db: Session, admin: PlatformAdmin, task: str, ip: str | None) -> None:
    reset(db, admin, f"model.{_task_or_404(task)}", ip)


def set_api_key(
    db: Session,
    ctx: AdminContext,
    client: OpenRouter,
    key: str,
    code: str,
    ip: str | None,
) -> ApiKeyOut:
    """Checked with OpenRouter, then the authenticator code asked again (whoever sets the key
    receives every prompt of every company), then stored encrypted."""
    admin = ctx.admin
    try:
        client.check_key(key)
    except KeyRefused:
        raise ApiError(422, "key_refused", "Clé refusée par OpenRouter.") from None
    except OpenRouterUnavailable:
        raise ApiError(
            503,
            "openrouter_unavailable",
            "OpenRouter ne répond pas : la clé n'est pas vérifiée, rien n'est changé.",
        ) from None
    admin_auth.confirm_code(db, admin, ctx.session, code, ip)  # 400 « Code incorrect. »
    last4 = key[-4:]
    store(db, KEY, admin, secret=crypto.encrypt(key, KEY), last4=last4)
    audit.record(db, "api_key_replaced", admin=admin, ip=ip, meta={"last4": last4})
    done(db)
    return api_key_out(client)


def reset_api_key(db: Session, admin: PlatformAdmin, ip: str | None) -> None:
    row = db.get(PlatformSetting, KEY)
    if row is None:
        return
    if not get_settings().openrouter_api_key:
        raise ApiError(
            409,
            "no_server_key",
            "Le serveur n'a pas de clé : remplacez la clé plutôt que de la retirer.",
        )
    db.delete(row)
    audit.record(db, "api_key_reset", admin=admin, ip=ip, meta={})
    done(db)


# ---------- imports and general settings (task 5) ------------------------------------------


def _source_or_404(source: str) -> str:
    if source not in IMPORTS:
        raise ApiError(404, "unknown_source", "Source inconnue.")
    return IMPORTS[source]


def _general_or_404(name: str) -> str:
    if name not in GENERAL:
        raise ApiError(404, "unknown_setting", "Réglage inconnu.")
    return name


def _import_out(db: Session, source: str) -> ImportSettingOut:
    return next(i for i in imports_out(db) if i.source == source)


def set_import(
    db: Session, admin: PlatformAdmin, source: str, enabled: bool, ip: str | None
) -> ImportSettingOut:
    name = _source_or_404(source)
    before = bool(runtime.effective(name))
    store(db, name, admin, value=enabled)
    meta = {"setting": name, "label": BY_NAME[name].label, "from": before, "to": enabled}
    audit.record(db, "setting_changed", admin=admin, ip=ip, meta=meta)
    done(db)
    return _import_out(db, source)


def reset_import(db: Session, admin: PlatformAdmin, source: str, ip: str | None) -> None:
    reset(db, admin, _source_or_404(source), ip)


def start_import(
    db: Session, admin: PlatformAdmin, queue: JobQueue, source: str, ip: str | None
) -> None:
    """« Importer maintenant »: refused when the source is off, or when a pass of it started
    less than ``2 × TENDER_JOB_TIMEOUT_SECONDS`` ago and still runs (an older one is dead)."""
    name = _source_or_404(source)
    if not runtime.effective(name):
        raise ApiError(409, "import_off", f"Activez d'abord l'import {source.upper()}.")
    alive = datetime.now(UTC) - timedelta(seconds=2 * TENDER_JOB_TIMEOUT_SECONDS)
    running = db.scalar(
        select(TenderImport.id).where(
            TenderImport.source == source,
            TenderImport.status == "running",
            TenderImport.created_at > alive,
        )
    )
    if running is not None:
        raise ApiError(409, "import_running", "Un passage est déjà en cours.")
    try:
        queue.enqueue_import_source(source)
    except Exception:
        logger.exception("could not enqueue the %s import", source)
        raise ApiError(503, "queue_unavailable", "File d'attente indisponible.") from None
    audit.record(db, "import_started", admin=admin, ip=ip, meta={"source": source})
    db.commit()


def _general_value(name: str, value: Any) -> int | str | bool:
    d = BY_NAME[name]
    if d.kind == "bool":
        if not isinstance(value, bool):
            raise ApiError(422, "invalid_value", "Oui ou non.")
        return value
    if d.kind == "int":
        low, high = d.minimum or 0, d.maximum or 0
        if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
            bounds = f"{low} à {high:,}".replace(",", " ")
            raise ApiError(422, "invalid_value", f"Un nombre entier de {bounds}.")
        return value
    text = str(value if value is not None else "").strip()
    if text:
        try:
            _EMAIL.validate_python(text)
        except ValidationError:
            raise ApiError(422, "invalid_value", "Adresse e-mail invalide.") from None
    return text  # empty: « aucune »


def set_general(
    db: Session, admin: PlatformAdmin, name: str, value: Any, ip: str | None
) -> GeneralSettingOut:
    _general_or_404(name)
    clean = _general_value(name, value)
    before = runtime.effective(name)
    store(db, name, admin, value=clean)
    meta = {"setting": name, "label": BY_NAME[name].label, "from": before, "to": clean}
    audit.record(db, "setting_changed", admin=admin, ip=ip, meta=meta)
    done(db)
    return general_out(name)


def reset_general(db: Session, admin: PlatformAdmin, name: str, ip: str | None) -> None:
    reset(db, admin, _general_or_404(name), ip)


# ---------- « À surveiller » --------------------------------------------------------------


def known_catalogue_ids(client: OpenRouter) -> set[str] | None:
    """The catalogue's identifiers for the overview: cached, else read within 5 seconds;
    ``None`` when OpenRouter does not answer (no line about the models then)."""
    known = cached_catalogue()
    if known is None:
        try:
            known = client.models(timeout=5)
        except OpenRouterUnavailable:
            return None
        with _cache_lock:
            global _cache
            _cache = (time.monotonic(), known)
    return {m.id for m in known}


def watch_alerts(catalogue_ids: set[str] | None) -> list[WatchItem]:
    alerts = []
    if runtime.snapshot().key_unreadable:
        title = "La clé OpenRouter enregistrée est illisible"
        alerts.append(WatchItem("red", "settings", title, None, None, None))
    if catalogue_ids is not None:
        for task, label in MODEL_LABELS.items():
            model = runtime.model_for_task(task)
            if model and catalogue_id(model) not in catalogue_ids:
                title = f"{label} : modèle retiré du catalogue OpenRouter"
                alerts.append(WatchItem("amber", "settings", title, None, None, None))
    return alerts
