"""CRM clients: list, record, contacts, sites, notes, import, and search by name (ADR-058)."""

import uuid
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response, UploadFile, status

from app.core.deps import CurrentAuth, ScopedDb, require_module
from app.integrations.recherche_entreprises import (
    CompanyDirectory,
    CompanyLookupUnavailable,
    get_company_directory,
)
from app.schemas.crm import (
    ClientIn,
    ClientItemOut,
    ClientKind,
    ClientOut,
    CompanyFoundOut,
    CompanySearchOut,
    ContactIn,
    ContactOut,
    CrmDashboardOut,
    NoteIn,
    NoteOut,
    SiteIn,
    SiteOut,
)
from app.schemas.crm_search import Search
from app.schemas.profile import ImportReportOut
from app.services import crm_clients as svc
from app.services import crm_dashboard
from app.services import sheet_import as sheets

router = APIRouter(prefix="/crm", tags=["crm"], dependencies=[Depends(require_module("crm"))])

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


@router.get("/dashboard")
def dashboard(ctx: CurrentAuth, db: ScopedDb) -> CrmDashboardOut:
    """Four figures, then what needs doing: quotes to follow up or about to expire, notices
    due, won dossiers without a contract."""
    return crm_dashboard.build(db, ctx.org, datetime.now(UTC), sees_prices=ctx.user.can_see_prices)


@router.get("/clients")
def list_clients(
    ctx: CurrentAuth,
    db: ScopedDb,
    kind: ClientKind | None = None,
    with_contract: bool = False,
    q: Search = None,
    archived: bool = False,
) -> list[ClientItemOut]:
    return svc.list_clients(
        db, ctx.org.id, kind=kind, with_contract=with_contract, q=q, archived=archived
    )


@router.post("/clients", status_code=status.HTTP_201_CREATED)
def create_client(data: ClientIn, ctx: CurrentAuth, db: ScopedDb) -> ClientOut:
    return svc.create_client(db, ctx.user, data)


# Declared before "/clients/{client_id}" so "template.xlsx" is not read as an id.
@router.get("/clients/template.xlsx")
def clients_template(_: CurrentAuth) -> Response:
    return Response(
        svc.template(),
        media_type=XLSX,
        headers={"Content-Disposition": 'attachment; filename="modele-clients-pilao.xlsx"'},
    )


# Plain ``def``: parsing and the DB session are blocking (run in the thread pool).
@router.post("/clients/import")
def import_clients(
    file: UploadFile,
    ctx: CurrentAuth,
    db: ScopedDb,
    dry_run: Annotated[bool, Query()] = False,
) -> ImportReportOut:
    """Add the new valid lines (Excel or CSV), skip the clients already there, report the rest."""
    content = file.file.read(sheets.MAX_BYTES + 1)
    return svc.import_clients(db, ctx.user, content, file.filename or "", dry_run)


@router.get("/clients/{client_id}")
def get_client(client_id: uuid.UUID, _: CurrentAuth, db: ScopedDb) -> ClientOut:
    return svc.client_out(db, svc.get_client(db, client_id))


@router.put("/clients/{client_id}")
def update_client(
    client_id: uuid.UUID, data: ClientIn, ctx: CurrentAuth, db: ScopedDb
) -> ClientOut:
    return svc.update_client(db, ctx.user, client_id, data)


@router.delete("/clients/{client_id}", status_code=status.HTTP_204_NO_CONTENT)
def archive_client(client_id: uuid.UUID, ctx: CurrentAuth, db: ScopedDb) -> None:
    svc.archive_client(db, ctx.user, client_id)


@router.post("/clients/{client_id}/restore")
def restore_client(client_id: uuid.UUID, ctx: CurrentAuth, db: ScopedDb) -> ClientOut:
    return svc.restore_client(db, ctx.user, client_id)


@router.post("/clients/{client_id}/contacts", status_code=status.HTTP_201_CREATED)
def add_contact(
    client_id: uuid.UUID, data: ContactIn, ctx: CurrentAuth, db: ScopedDb
) -> ContactOut:
    return svc.add_contact(db, ctx.user, client_id, data)


@router.put("/contacts/{contact_id}")
def update_contact(
    contact_id: uuid.UUID, data: ContactIn, _: CurrentAuth, db: ScopedDb
) -> ContactOut:
    return svc.update_contact(db, contact_id, data)


@router.delete("/contacts/{contact_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_contact(contact_id: uuid.UUID, _: CurrentAuth, db: ScopedDb) -> None:
    svc.delete_contact(db, contact_id)


@router.post("/clients/{client_id}/sites", status_code=status.HTTP_201_CREATED)
def add_site(client_id: uuid.UUID, data: SiteIn, ctx: CurrentAuth, db: ScopedDb) -> SiteOut:
    return svc.add_site(db, ctx.user, client_id, data)


@router.put("/sites/{site_id}")
def update_site(site_id: uuid.UUID, data: SiteIn, _: CurrentAuth, db: ScopedDb) -> SiteOut:
    return svc.update_site(db, site_id, data)


@router.delete("/sites/{site_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_site(site_id: uuid.UUID, _: CurrentAuth, db: ScopedDb) -> None:
    svc.delete_site(db, site_id)


@router.post("/clients/{client_id}/notes", status_code=status.HTTP_201_CREATED)
def add_note(client_id: uuid.UUID, data: NoteIn, ctx: CurrentAuth, db: ScopedDb) -> NoteOut:
    return svc.add_note(db, ctx.user, client_id, data)


@router.delete("/notes/{note_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_note(note_id: uuid.UUID, _: CurrentAuth, db: ScopedDb) -> None:
    svc.delete_note(db, note_id)


@router.get("/companies/search")
def search_companies(
    _: CurrentAuth,
    q: Annotated[str, Query(min_length=3, max_length=100)],
    directory: Annotated[CompanyDirectory, Depends(get_company_directory)],
) -> CompanySearchOut:
    """Companies of the national directory by name, to fill a new client in one click."""
    try:
        found = directory.search_companies(q.strip(), limit=5)
    except CompanyLookupUnavailable:
        return CompanySearchOut(available=False, results=[])
    return CompanySearchOut(
        available=True,
        results=[
            CompanyFoundOut(
                siret=f.siret,
                name=f.name,
                address_line=f.address_line,
                postal_code=f.postal_code,
                city=f.city,
            )
            for f in found
        ],
    )
