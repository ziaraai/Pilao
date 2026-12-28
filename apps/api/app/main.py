from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from threading import Thread

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from redis import Redis
from redis.exceptions import RedisError
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.core.compress import CompressMiddleware
from app.core.config import get_settings
from app.core.errors import install_error_handlers
from app.core.limits import BodySizeLimitMiddleware
from app.core.logging import configure_logging
from app.core.price_mask import PriceMaskMiddleware
from app.core.warm import settle
from app.db.session import get_sessionmaker
from app.routers import (
    admin,
    agent_link,
    ask_form,
    assistant,
    auth,
    bids,
    client_requests,
    companies,
    credits,
    crm_clients,
    crm_contracts,
    crm_invoices,
    crm_orders,
    crm_picks,
    crm_planning,
    crm_projects,
    crm_quotes,
    crm_requests,
    crm_search,
    crm_stats,
    crm_stock,
    crm_team,
    dashboard,
    dce_desk,
    dce_mail,
    dce_retrieval,
    dce_uploads,
    document_settings,
    documents,
    feedback,
    files,
    knowledge,
    mailbox,
    members,
    memoir,
    missing,
    organization,
    pricing,
    profile,
    profile_reads,
    quote_imports,
    quote_page,
    quotes,
    surfaces,
    tenders,
    to_fill,
    vault,
    voice,
)
from app.storage.antivirus import get_scanner


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    problems = get_settings().production_problems()
    if problems:  # fail closed: never serve with development settings (ADR-025)
        raise RuntimeError("Configuration de production incomplète : " + " ".join(problems))
    get_scanner()  # production without CLAMAV_HOST: refuse to start (ADR-011), fail closed
    # aside, the API answers meanwhile: the first question to the assistant does not wait for it
    Thread(target=settle, daemon=True).start()
    yield


configure_logging()
app = FastAPI(title="Pilao API", lifespan=lifespan)
install_error_handlers(app)
app.add_middleware(PriceMaskMiddleware)
app.add_middleware(BodySizeLimitMiddleware)
# The web app (APP_BASE_URL) calls the API with the session cookie: only that origin is allowed.
app.add_middleware(
    CORSMiddleware,
    allow_origins=[get_settings().app_base_url],
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
    # the reader of files takes a PDF in pieces (ADR-082); in production, all is on one address
    allow_headers=["Content-Type", "Range"],
    expose_headers=["Accept-Ranges", "Content-Range", "Content-Length"],
)
app.add_middleware(CompressMiddleware)  # the last one added: around all the others
app.include_router(auth.router)
app.include_router(companies.router)
app.include_router(profile.router)
app.include_router(profile_reads.router)
app.include_router(files.router)
app.include_router(knowledge.router)
app.include_router(vault.router)
app.include_router(dce_mail.router)
app.include_router(dce_retrieval.router)  # before bids: /bids/{id}/dce/{version}
app.include_router(dce_uploads.router)  # before bids too
app.include_router(bids.router)
app.include_router(memoir.router)
app.include_router(documents.router)
app.include_router(tenders.router)
app.include_router(dashboard.router)
app.include_router(credits.router)
app.include_router(missing.router)
app.include_router(to_fill.router)
app.include_router(ask_form.router)
app.include_router(pricing.profile_prices_router)
app.include_router(pricing.router)
app.include_router(surfaces.router)
app.include_router(quotes.router)
app.include_router(document_settings.router)
app.include_router(mailbox.router)
app.include_router(crm_clients.router)
app.include_router(crm_search.router)
app.include_router(assistant.router)
app.include_router(voice.router)
app.include_router(crm_quotes.router)
app.include_router(quote_imports.router)
app.include_router(crm_contracts.router)
app.include_router(crm_team.router)
app.include_router(crm_planning.router)
app.include_router(crm_projects.router)
app.include_router(crm_invoices.router)
app.include_router(crm_stats.router)
app.include_router(crm_stock.router)
app.include_router(crm_orders.router)
app.include_router(crm_picks.router)
app.include_router(agent_link.router)
app.include_router(quote_page.router)
app.include_router(client_requests.router)
app.include_router(crm_requests.router)
app.include_router(organization.router)
app.include_router(members.router)
app.include_router(feedback.router)
app.include_router(dce_desk.router)
app.include_router(admin.router)


@app.get("/health")
def health() -> dict[str, str]:
    get_settings()
    return {"status": "ok"}


@app.get("/ready")
def ready() -> JSONResponse:
    """For the load balancer: the API answers only when its database and Redis answer."""
    checks: dict[str, str] = {}
    try:
        with get_sessionmaker()() as db:
            db.execute(text("select 1"))
        checks["database"] = "ok"
    except SQLAlchemyError:
        checks["database"] = "unavailable"
    try:
        Redis.from_url(get_settings().redis_url, socket_timeout=2).ping()
        checks["redis"] = "ok"
    except RedisError:
        checks["redis"] = "unavailable"
    ok = all(v == "ok" for v in checks.values())
    return JSONResponse({"status": "ok" if ok else "unavailable", **checks}, 200 if ok else 503)
