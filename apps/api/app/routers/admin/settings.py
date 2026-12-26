"""Platform settings (lot 5, ADR-044): AI models, the OpenRouter key, imports, general."""

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, Request, Response

from app.ai.openrouter import OpenRouter, get_openrouter
from app.core.admin_deps import AdminDb, AdminReadDb, CurrentAdmin
from app.core.net import client_ip
from app.integrations.imap_mailbox import Opener, get_mailbox_opener
from app.schemas.admin import (
    ApiKeyIn,
    ApiKeyOut,
    BalanceOut,
    CatalogueModelOut,
    DceMailPasswordIn,
    DceMailSettingOut,
    DceMailSwitchIn,
    DceMailTestOut,
    DceRobotSettingOut,
    DceRobotSwitchIn,
    GeneralSettingOut,
    GeneralValueIn,
    ImportSettingOut,
    ImportSwitchIn,
    LiveChoiceIn,
    LiveKeyIn,
    LiveKitIn,
    LiveKitTestOut,
    LiveSettingOut,
    LiveSwitchIn,
    LiveTestOut,
    LiveVoicesOut,
    ModelChoiceIn,
    ModelSettingOut,
    SettingsOut,
    SmtpIn,
    SmtpOut,
    SmtpTestOut,
    VoiceSettingOut,
    VoiceSwitchIn,
    VoiceTestOut,
    WebSearchIn,
    WebSearchOut,
    WebSearchTestOut,
)
from app.services.admin import balances
from app.services.admin import live as live_svc
from app.services.admin import livekit as livekit_svc
from app.services.admin import settings as svc
from app.services.admin import smtp as smtp_svc
from app.services.admin import voice as voice_svc
from app.workers.queue import JobQueue, get_job_queue

router = APIRouter(prefix="/admin/settings", tags=["admin"])
Client = Annotated[OpenRouter, Depends(get_openrouter)]
Mailboxes = Annotated[Opener, Depends(get_mailbox_opener)]


@router.get("")
def settings_state(db: AdminReadDb, client: Client) -> SettingsOut:
    return svc.state(db, client, voice_svc.voice_out(), live_svc.live_out(db), smtp_svc.smtp_out())


@router.get("/balances/{service}")
def balance(
    service: Literal["openrouter", "elevenlabs"], _: CurrentAdmin, client: Client
) -> BalanceOut:
    """What is left on the account, asked now: one service at a time, neither waits for the
    other."""
    return balances.elevenlabs() if service == "elevenlabs" else balances.openrouter(client)


@router.get("/catalogue")
def models_catalogue(task: str, _: CurrentAdmin, client: Client) -> list[CatalogueModelOut]:
    return svc.catalogue(client, task)


@router.put("/models/{task}")
def choose_model(
    task: str, data: ModelChoiceIn, request: Request, ctx: CurrentAdmin, db: AdminDb, client: Client
) -> ModelSettingOut:
    return svc.set_model(db, ctx.admin, client, task, data.model_id, client_ip(request))


@router.delete("/models/{task}", status_code=204)
def reset_model(task: str, request: Request, ctx: CurrentAdmin, db: AdminDb) -> Response:
    svc.reset_model(db, ctx.admin, task, client_ip(request))
    return Response(status_code=204)


@router.put("/api-key")
def replace_key(
    data: ApiKeyIn, request: Request, ctx: CurrentAdmin, db: AdminDb, client: Client
) -> ApiKeyOut:
    return svc.set_api_key(db, ctx, client, data.key, data.code, client_ip(request))


@router.delete("/api-key", status_code=204)
def reset_key(request: Request, ctx: CurrentAdmin, db: AdminDb) -> Response:
    svc.reset_api_key(db, ctx.admin, client_ip(request))
    return Response(status_code=204)


@router.put("/imports/{source}")
def switch_import(
    source: str, data: ImportSwitchIn, request: Request, ctx: CurrentAdmin, db: AdminDb
) -> ImportSettingOut:
    return svc.set_import(db, ctx.admin, source, data.enabled, client_ip(request))


@router.delete("/imports/{source}", status_code=204)
def reset_import(source: str, request: Request, ctx: CurrentAdmin, db: AdminDb) -> Response:
    svc.reset_import(db, ctx.admin, source, client_ip(request))
    return Response(status_code=204)


@router.post("/imports/{source}/run", status_code=202)
def import_now(
    source: str,
    request: Request,
    ctx: CurrentAdmin,
    db: AdminDb,
    queue: Annotated[JobQueue, Depends(get_job_queue)],
) -> Response:
    svc.start_import(db, ctx.admin, queue, source, client_ip(request))
    return Response(status_code=202)


@router.put("/dce-robot")
def switch_dce_robot(
    data: DceRobotSwitchIn, request: Request, ctx: CurrentAdmin, db: AdminDb
) -> DceRobotSettingOut:
    """The DCE robot on or off for every company (spec « Récupération des DCE », § 4.5)."""
    return svc.set_dce_robot(db, ctx.admin, data.enabled, client_ip(request))


@router.delete("/dce-robot", status_code=204)
def reset_dce_robot(request: Request, ctx: CurrentAdmin, db: AdminDb) -> Response:
    svc.reset_dce_robot(db, ctx.admin, client_ip(request))
    return Response(status_code=204)


@router.put("/general/{name}")
def change_general(
    name: str, data: GeneralValueIn, request: Request, ctx: CurrentAdmin, db: AdminDb
) -> GeneralSettingOut:
    return svc.set_general(db, ctx.admin, name, data.value, client_ip(request))


@router.delete("/general/{name}", status_code=204)
def reset_general(name: str, request: Request, ctx: CurrentAdmin, db: AdminDb) -> Response:
    svc.reset_general(db, ctx.admin, name, client_ip(request))
    return Response(status_code=204)


@router.put("/dce-mail")
def switch_dce_mail(
    data: DceMailSwitchIn, request: Request, ctx: CurrentAdmin, db: AdminDb
) -> DceMailSettingOut:
    """The DCE e-mail address on or off for every company (ADR-055)."""
    return svc.set_dce_mail(db, ctx.admin, data.enabled, client_ip(request))


@router.put("/dce-mail/password")
def replace_dce_mail_password(
    data: DceMailPasswordIn, request: Request, ctx: CurrentAdmin, db: AdminDb, opener: Mailboxes
) -> DceMailSettingOut:
    return svc.set_dce_mail_password(db, ctx, opener, data.password, data.code, client_ip(request))


@router.delete("/dce-mail/password", status_code=204)
def reset_dce_mail_password(request: Request, ctx: CurrentAdmin, db: AdminDb) -> Response:
    svc.reset_dce_mail_password(db, ctx.admin, client_ip(request))
    return Response(status_code=204)


@router.post("/dce-mail/test")
def try_dce_mail(ctx: CurrentAdmin, opener: Mailboxes) -> DceMailTestOut:
    return svc.try_dce_mail(opener)


@router.put("/smtp")
def set_smtp(data: SmtpIn, request: Request, ctx: CurrentAdmin, db: AdminDb) -> SmtpOut:
    """The mail server of Pilao's e-mails, tried with a real one first (ADR-091)."""
    return smtp_svc.set_smtp(db, ctx, data, client_ip(request))


@router.delete("/smtp", status_code=204)
def reset_smtp(request: Request, ctx: CurrentAdmin, db: AdminDb) -> Response:
    smtp_svc.reset_smtp(db, ctx.admin, client_ip(request))
    return Response(status_code=204)


@router.post("/smtp/test")
def try_smtp(ctx: CurrentAdmin) -> SmtpTestOut:
    return smtp_svc.try_smtp(ctx.admin)


@router.put("/web-search")
def switch_web_search(
    data: WebSearchIn, request: Request, ctx: CurrentAdmin, db: AdminDb
) -> WebSearchOut:
    """The assistant's search on the Internet on or off for every company (ADR-088)."""
    return svc.set_web_search(db, ctx.admin, data.enabled, client_ip(request))


@router.post("/web-search/test")
def try_web_search(ctx: CurrentAdmin, db: AdminDb) -> WebSearchTestOut:
    """A real search, with the answer, its sites and its price."""
    return svc.try_web_search(db)


@router.put("/voice")
def switch_voice(
    data: VoiceSwitchIn, request: Request, ctx: CurrentAdmin, db: AdminDb
) -> VoiceSettingOut:
    """The assistant's voice on or off for every company (ADR-071)."""
    return voice_svc.set_voice(db, ctx.admin, data.enabled, client_ip(request))


@router.post("/voice/test")
def try_voice(request: Request, ctx: CurrentAdmin, db: AdminDb, client: Client) -> VoiceTestOut:
    """A French sentence said, then written down again: what works is kept."""
    return voice_svc.try_voice(db, ctx.admin, client, client_ip(request))


@router.put("/live")
def switch_live(
    data: LiveSwitchIn, request: Request, ctx: CurrentAdmin, db: AdminDb
) -> LiveSettingOut:
    """The live conversation on or off for every company (ADR-073)."""
    return live_svc.set_live(db, ctx.admin, data.enabled, client_ip(request))


@router.put("/live/key")
def replace_live_key(
    data: LiveKeyIn, request: Request, ctx: CurrentAdmin, db: AdminDb
) -> LiveSettingOut:
    return live_svc.set_key(db, ctx, data.key.strip(), data.code, client_ip(request))


@router.delete("/live/key", status_code=204)
def remove_live_key(request: Request, ctx: CurrentAdmin, db: AdminDb) -> Response:
    live_svc.remove_key(db, ctx.admin, client_ip(request))
    return Response(status_code=204)


@router.post("/live/test")
def try_live(
    request: Request, ctx: CurrentAdmin, db: AdminDb, choice: LiveChoiceIn | None = None
) -> LiveTestOut:
    """A real conversation of one sentence at ElevenLabs, answered by Pilao, with the voice and
    the settings of the screen: kept when it works."""
    return live_svc.try_live(db, ctx.admin, choice, client_ip(request))


@router.put("/livekit")
def set_livekit(
    data: LiveKitIn, request: Request, ctx: CurrentAdmin, db: AdminDb
) -> LiveSettingOut:
    """The LiveKit project, second choice of the live conversation (ADR-094)."""
    livekit_svc.set_project(db, ctx, data, client_ip(request))
    return live_svc.live_out(db)


@router.delete("/livekit", status_code=204)
def remove_livekit(request: Request, ctx: CurrentAdmin, db: AdminDb) -> Response:
    livekit_svc.remove_project(db, ctx.admin, client_ip(request))
    return Response(status_code=204)


@router.post("/livekit/test")
def try_livekit(request: Request, ctx: CurrentAdmin, db: AdminDb) -> LiveKitTestOut:
    """A real conversation in a room: Pilao answers one question, then hears itself."""
    out = livekit_svc.try_it(db, ctx.admin, client_ip(request))
    return LiveKitTestOut(**out, live=live_svc.live_out(db))


@router.put("/livekit/choice")
def choose_livekit(
    data: LiveSwitchIn, request: Request, ctx: CurrentAdmin, db: AdminDb
) -> LiveSettingOut:
    """LiveKit or ElevenLabs for the next conversations."""
    livekit_svc.choose(db, ctx.admin, data.enabled, client_ip(request))
    return live_svc.live_out(db)


@router.get("/live/voices")
def live_voices(
    ctx: CurrentAdmin,
    language: Annotated[str, Query(pattern="^[a-z]{2}$")] = "fr",
    gender: Annotated[str, Query(pattern="^(male|female)?$")] = "",
    q: Annotated[str, Query(max_length=80)] = "",
    page: Annotated[int, Query(ge=0, le=50)] = 0,
) -> LiveVoicesOut:
    """The voices to choose from (ADR-076): the account's, then ElevenLabs' library."""
    return live_svc.voices(language, gender, q, page)
