"""The clients of the CRM (module CRM, lot 1, ADR-058): their record, contacts, sites, notes,
the import of a list, and the buyer of a dossier as a client."""

import csv
import io
import uuid
from datetime import UTC, datetime
from typing import Any

from openpyxl import Workbook
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import ApiError
from app.db.models import (
    AuditLog,
    Bid,
    CrmClient,
    CrmContact,
    CrmContract,
    CrmNote,
    CrmSite,
    Quote,
    User,
)
from app.domain.crm import matches, normalize_name
from app.schemas.crm import (
    ClientIn,
    ClientItemOut,
    ClientOut,
    ContactIn,
    ContactOut,
    HistoryItemOut,
    NoteIn,
    NoteOut,
    SiteIn,
    SiteOut,
)
from app.schemas.profile import ImportErrorOut, ImportReportOut
from app.services import crm_invoices, profile_sources
from app.services import sheet_import as sheets
from app.services.crm_billing_settings import paris_today
from app.services.sheet_import import RowResult, Sheet, present, text

ARCHIVED_ALREADY = (
    "Ce client existe déjà, archivé : {}. Remettez-le depuis « Archivés », dans Clients."
)
NOT_FOUND = "Client introuvable."
STAGE_NAMES = {"draft": "brouillon", "sent": "envoyé", "accepted": "accepté", "lost": "perdu"}
CONTRACT_NAMES = {"active": "actif", "paused": "en pause", "stopped": "arrêté"}
BID_NAMES = {
    "to_review": "à étudier",
    "in_progress": "en cours",
    "submitted": "offre déposée",
    "won": "gagné",
    "lost": "perdu",
    "dropped": "abandonné",
}


def _audit(db: Session, user: User, action: str, entity: str, entity_id: uuid.UUID) -> None:
    db.add(
        AuditLog(
            org_id=user.org_id,
            user_id=user.id,
            action=action,
            entity=entity,
            entity_id=entity_id,
            meta={},
        )
    )


# ---------- one client ---------------------------------------------------------------------


def get_client(db: Session, client_id: uuid.UUID) -> CrmClient:
    client = db.get(CrmClient, client_id)  # the session is scoped: another company's is None
    if client is None:
        raise ApiError(404, "not_found", NOT_FOUND)
    return client


def _same_siret(
    db: Session, org_id: uuid.UUID, siret: str | None, but: uuid.UUID | None = None
) -> None:
    if siret is None:
        return
    query = select(CrmClient).where(CrmClient.org_id == org_id, CrmClient.siret == siret)
    if but is not None:
        query = query.where(CrmClient.id != but)
    other = db.scalar(query.limit(1))
    if other is not None:
        if other.archived_at is not None:
            raise ApiError(409, "duplicate", ARCHIVED_ALREADY.format(other.name))
        raise ApiError(409, "duplicate", f"Ce client existe déjà : {other.name}.")


def add_client(db: Session, user: User, data: ClientIn) -> CrmClient:
    """A new client. Caller commits."""
    _same_siret(db, user.org_id, data.siret)
    client = CrmClient(org_id=user.org_id, created_by=user.id, **data.model_dump())
    db.add(client)
    db.flush()
    _audit(db, user, "create", "crm_client", client.id)
    return client


def create_client(db: Session, user: User, data: ClientIn) -> ClientOut:
    client = add_client(db, user, data)
    db.commit()
    return client_out(db, client)


def update_client(db: Session, user: User, client_id: uuid.UUID, data: ClientIn) -> ClientOut:
    client = get_client(db, client_id)
    _same_siret(db, client.org_id, data.siret, but=client.id)
    watched = profile_sources.watch_references(db, client=client)
    for key, value in data.model_dump().items():
        setattr(client, key, value)
    profile_sources.follow_references(db, watched)
    _audit(db, user, "update", "crm_client", client.id)
    db.commit()
    return client_out(db, client)


def archive_client(db: Session, user: User, client_id: uuid.UUID) -> None:
    """A client is archived, never deleted: its quotes and contracts keep it."""
    client = get_client(db, client_id)
    if client.archived_at is None:
        client.archived_at = datetime.now(UTC)
        _audit(db, user, "archive", "crm_client", client.id)
        db.commit()


def restore_client(db: Session, user: User, client_id: uuid.UUID) -> ClientOut:
    client = get_client(db, client_id)
    if client.archived_at is not None:
        client.archived_at = None
        _audit(db, user, "restore", "crm_client", client.id)
        db.commit()
    return client_out(db, client)


def _history(db: Session, client: CrmClient) -> list[HistoryItemOut]:
    items: list[HistoryItemOut] = []
    for q in db.scalars(select(Quote).where(Quote.client_id == client.id)):
        bid = db.get(Bid, q.bid_id) if q.bid_id else None
        title = q.title or (bid.title if bid else None) or "Devis"
        items.append(
            HistoryItemOut(
                kind="quote",
                id=q.id,
                at=q.created_at,
                title=title,
                detail=f"Devis {q.number} · {STAGE_NAMES.get(q.stage, q.stage)}",
            )
        )
    for k in db.scalars(select(CrmContract).where(CrmContract.client_id == client.id)):
        items.append(
            HistoryItemOut(
                kind="contract",
                id=k.id,
                at=k.created_at,
                title=k.title,
                detail=f"Contrat {k.number} · {CONTRACT_NAMES.get(k.status, k.status)}",
            )
        )
    for b in db.scalars(select(Bid).where(Bid.client_id == client.id)):
        kind = "Consultation" if b.kind == "consultation" else "Appel d'offres"
        items.append(
            HistoryItemOut(
                kind="bid",
                id=b.id,
                at=b.created_at,
                title=b.title,
                detail=f"{kind} · {BID_NAMES.get(b.status, b.status)}",
            )
        )
    for n in db.scalars(select(CrmNote).where(CrmNote.client_id == client.id)):
        items.append(HistoryItemOut(kind="note", id=n.id, at=n.created_at, title=n.body))
    return sorted(items, key=lambda h: h.at, reverse=True)


def client_out(db: Session, client: CrmClient) -> ClientOut:
    contacts = db.scalars(
        select(CrmContact).where(CrmContact.client_id == client.id).order_by(CrmContact.created_at)
    )
    sites = db.scalars(
        select(CrmSite).where(CrmSite.client_id == client.id).order_by(CrmSite.created_at)
    )
    return ClientOut(
        id=client.id,
        kind=client.kind,
        name=client.name,
        siret=client.siret,
        address_line=client.address_line,
        postal_code=client.postal_code,
        city=client.city,
        phone=client.phone,
        email=client.email,
        notes=client.notes,
        vat_number=client.vat_number,
        archived_at=client.archived_at,
        contacts=[ContactOut.model_validate(c) for c in contacts],
        sites=[SiteOut.model_validate(s) for s in sites],
        history=_history(db, client),
    )


# ---------- the list -----------------------------------------------------------------------


def contact_names(db: Session) -> dict[uuid.UUID, list[str]]:
    """The names of the contacts of each client: a client is found by them too."""
    names: dict[uuid.UUID, list[str]] = {}
    for contact in db.scalars(select(CrmContact)):  # the session is scoped
        names.setdefault(contact.client_id, []).append(contact.name)
    return names


def list_clients(
    db: Session,
    org_id: uuid.UUID,
    kind: str | None = None,
    with_contract: bool = False,
    q: str | None = None,
    archived: bool = False,
) -> list[ClientItemOut]:
    aside = CrmClient.archived_at
    shown = aside.is_not(None) if archived else aside.is_(None)
    clients = list(db.scalars(select(CrmClient).where(CrmClient.org_id == org_id, shown)))
    if kind:
        clients = [c for c in clients if c.kind == kind]
    contacts = contact_names(db)
    open_quotes: dict[uuid.UUID, int] = {}
    signed: dict[uuid.UUID, int] = {}
    for quote in db.scalars(
        select(Quote).where(Quote.org_id == org_id, Quote.client_id.is_not(None))
    ):
        assert quote.client_id is not None
        if quote.stage in ("draft", "sent"):
            open_quotes[quote.client_id] = open_quotes.get(quote.client_id, 0) + 1
        elif quote.stage == "accepted":
            signed[quote.client_id] = signed.get(quote.client_id, 0) + (quote.total_ht_cents or 0)
    active: dict[uuid.UUID, int] = {}
    for contract in db.scalars(
        select(CrmContract).where(CrmContract.org_id == org_id, CrmContract.status == "active")
    ):
        active[contract.client_id] = active.get(contract.client_id, 0) + 1
        signed[contract.client_id] = signed.get(contract.client_id, 0) + contract.annual_price_cents
    if with_contract:
        clients = [c for c in clients if active.get(c.id)]
    clients = [c for c in clients if matches(q, [c.name, c.city, c.siret, *contacts.get(c.id, [])])]
    clients.sort(key=lambda c: normalize_name(c.name))
    money = crm_invoices.client_money(db, paris_today())
    return [
        ClientItemOut(
            id=c.id,
            kind=c.kind,
            name=c.name,
            city=c.city,
            phone=c.phone,
            open_quotes=open_quotes.get(c.id, 0),
            active_contracts=active.get(c.id, 0),
            signed_ht_cents=signed.get(c.id, 0),
            invoiced_12m_ht_cents=money.get(c.id, (0, 0))[0],
            to_collect_ttc_cents=money.get(c.id, (0, 0))[1],
        )
        for c in clients
    ]


# ---------- contacts, sites, notes ---------------------------------------------------------


def add_contact(db: Session, user: User, client_id: uuid.UUID, data: ContactIn) -> ContactOut:
    client = get_client(db, client_id)
    contact = CrmContact(org_id=client.org_id, client_id=client.id, **data.model_dump())
    db.add(contact)
    db.commit()
    return ContactOut.model_validate(contact)


def _contact(db: Session, contact_id: uuid.UUID) -> CrmContact:
    contact = db.get(CrmContact, contact_id)
    if contact is None:
        raise ApiError(404, "not_found", "Contact introuvable.")
    return contact


def update_contact(db: Session, contact_id: uuid.UUID, data: ContactIn) -> ContactOut:
    contact = _contact(db, contact_id)
    for key, value in data.model_dump().items():
        setattr(contact, key, value)
    db.commit()
    return ContactOut.model_validate(contact)


def delete_contact(db: Session, contact_id: uuid.UUID) -> None:
    db.delete(_contact(db, contact_id))
    db.commit()


def add_site(db: Session, user: User, client_id: uuid.UUID, data: SiteIn) -> SiteOut:
    client = get_client(db, client_id)
    site = CrmSite(org_id=client.org_id, client_id=client.id, **data.model_dump())
    db.add(site)
    db.commit()
    return SiteOut.model_validate(site)


def get_site(db: Session, site_id: uuid.UUID) -> CrmSite:
    site = db.get(CrmSite, site_id)
    if site is None:
        raise ApiError(404, "not_found", "Adresse introuvable.")
    return site


def update_site(db: Session, site_id: uuid.UUID, data: SiteIn) -> SiteOut:
    site = get_site(db, site_id)
    for key, value in data.model_dump().items():
        setattr(site, key, value)
    db.commit()
    return SiteOut.model_validate(site)


def delete_site(db: Session, site_id: uuid.UUID) -> None:
    db.delete(get_site(db, site_id))
    db.commit()


def add_note(db: Session, user: User, client_id: uuid.UUID, data: NoteIn) -> NoteOut:
    client = get_client(db, client_id)
    note = CrmNote(org_id=client.org_id, client_id=client.id, body=data.body, author_id=user.id)
    db.add(note)
    db.commit()
    return NoteOut.model_validate(note)


def delete_note(db: Session, note_id: uuid.UUID) -> None:
    note = db.get(CrmNote, note_id)
    if note is None:
        raise ApiError(404, "not_found", "Note introuvable.")
    db.delete(note)
    db.commit()


# ---------- the buyer of a dossier ---------------------------------------------------------


def ensure_bid_client(db: Session, bid: Bid) -> CrmClient:
    """The client of a dossier: the one already linked, else the client of the same name
    (dossiers carry no SIRET of the buyer), else a new one. Caller commits."""
    if bid.client_id is not None:
        linked = db.get(CrmClient, bid.client_id)
        if linked is not None:
            return linked
    name = (bid.buyer_name or "").strip() or bid.title
    wanted = normalize_name(name)
    for client in db.scalars(
        select(CrmClient)
        .where(CrmClient.org_id == bid.org_id, CrmClient.archived_at.is_(None))
        .order_by(CrmClient.created_at)
    ):
        if normalize_name(client.name) == wanted:
            bid.client_id = client.id
            return client
    client = CrmClient(
        org_id=bid.org_id,
        kind="public" if bid.kind == "tender" else "company",
        name=name,
        address_line=bid.client_address,
        phone=bid.contact_phone,
        email=bid.contact_email,
    )
    db.add(client)
    db.flush()
    if bid.contact_name or bid.contact_email:
        db.add(
            CrmContact(
                org_id=bid.org_id,
                client_id=client.id,
                name=bid.contact_name or bid.contact_email or "",
                email=bid.contact_email,
                phone=bid.contact_phone,
            )
        )
    bid.client_id = client.id
    return client


# ---------- import -------------------------------------------------------------------------


class ClientRow(ClientIn):
    contact: str | None = None


KINDS_TYPED = {"particulier": "individual", "public": "public", "acheteur public": "public"}


def _cell_siret(value: Any) -> str | None:
    if isinstance(value, float) and value.is_integer():
        value = int(value)  # a SIRET typed as a number in Excel
    return text(value)


def _row(values: dict[str, Any]) -> ClientRow:
    kind = KINDS_TYPED.get(sheets.norm(text(values.get("kind")) or ""), "company")
    return ClientRow(
        kind=kind,
        **present(
            name=text(values.get("name")),
            siret=_cell_siret(values.get("siret")),
            contact=text(values.get("contact")),
            email=text(values.get("email")),
            phone=text(values.get("phone")),
            address_line=text(values.get("address_line")),
            postal_code=_cell_siret(values.get("postal_code")),
            city=text(values.get("city")),
        ),
    )


CLIENTS: Sheet[ClientRow] = Sheet(
    title="Clients",
    columns=(
        ("name", "Nom", True),
        ("kind", "Type", False),
        ("siret", "SIRET", False),
        ("contact", "Contact", False),
        ("email", "E-mail", False),
        ("phone", "Téléphone", False),
        ("address_line", "Adresse", False),
        ("postal_code", "Code postal", False),
        ("city", "Ville", False),
    ),
    to_model=_row,
    help_lines=(
        "Une ligne = un client (ex. Résidence Les Tilleuls, Lyon).",
        "Colonne obligatoire : Nom.",
        "Type : Entreprise, Acheteur public ou Particulier (Entreprise si la case est vide).",
        "SIRET : 14 chiffres (facultatif). Contact : la personne à joindre (facultatif).",
        "Un client déjà présent (même SIRET, ou même nom dans la même ville) n'est pas ajouté.",
        "Ne modifiez pas la ligne d'en-tête. 500 lignes maximum par import.",
    ),
    aliases={
        "raison sociale": "name",
        "societe": "name",
        "client": "name",
        "nom du client": "name",
        "tel": "phone",
        "telephone": "phone",
        "portable": "phone",
        "mail": "email",
        "email": "email",
        "cp": "postal_code",
        "commune": "city",
        "adresse": "address_line",
    },
)


def template() -> bytes:
    return sheets.build_template(CLIENTS)


def csv_to_workbook(data: bytes) -> bytes:
    """A CSV file as an Excel workbook, for the one reader of imports: « ; » or « , », UTF-8
    or the Windows encoding of French office software."""
    if len(data) > sheets.MAX_BYTES:
        raise ApiError(413, "file_too_large", "Fichier trop volumineux (5 Mo maximum).")
    try:
        content = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        content = data.decode("cp1252", errors="replace")
    try:
        dialect: Any = csv.Sniffer().sniff(content[:4096], delimiters=";,\t")
    except csv.Error:
        dialect = csv.excel
    wb = Workbook()
    ws = wb.active
    assert ws is not None
    for count, row in enumerate(csv.reader(io.StringIO(content), dialect)):
        if count > sheets.MAX_SCANNED_ROWS:
            raise ApiError(422, "too_many_rows", f"{sheets.MAX_ROWS} lignes maximum par import.")
        ws.append(row[: sheets.MAX_COLUMNS])
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def import_clients(
    db: Session, user: User, content: bytes, filename: str, dry_run: bool
) -> ImportReportOut:
    """Add the new valid lines; skip the clients already there and the lines repeated in the
    file (same SIRET, or same name in the same town); report the others."""
    if filename.lower().endswith(".csv"):
        content = csv_to_workbook(content)
    results, ignored = sheets.parse_workbook(content, CLIENTS)
    existing = list(db.scalars(select(CrmClient).where(CrmClient.org_id == user.org_id)))
    by_siret = {c.siret: c.name for c in existing if c.siret}
    by_name = {(normalize_name(c.name), normalize_name(c.city or "")): c.name for c in existing}
    seen_siret: dict[str, int] = {}
    seen_name: dict[tuple[str, str], int] = {}
    new: list[RowResult[ClientRow]] = []
    skipped: list[ImportErrorOut] = []
    errors: list[ImportErrorOut] = []
    for r in results:
        if r.data is None:
            errors.append(ImportErrorOut(row=r.row, message=r.error or ""))
            continue
        key = (normalize_name(r.data.name), normalize_name(r.data.city or ""))
        siret = r.data.siret
        if siret and siret in by_siret:
            message = f"Déjà dans vos clients : {by_siret[siret]} (même SIRET)."
        elif key in by_name:
            message = f"Déjà dans vos clients : {by_name[key]} (même nom, même ville)."
        elif siret and siret in seen_siret:
            message = f"Déjà plus haut dans le fichier (ligne {seen_siret[siret]})."
        elif key in seen_name:
            message = f"Déjà plus haut dans le fichier (ligne {seen_name[key]})."
        else:
            new.append(r)
            if siret:
                seen_siret[siret] = r.row
            seen_name[key] = r.row
            continue
        skipped.append(ImportErrorOut(row=r.row, message=message))
    if not dry_run and new:
        for r in new:
            assert r.data is not None
            fields = r.data.model_dump(exclude={"contact"})
            client = CrmClient(org_id=user.org_id, created_by=user.id, **fields)
            db.add(client)
            db.flush()
            if r.data.contact:
                db.add(CrmContact(org_id=user.org_id, client_id=client.id, name=r.data.contact))
        db.add(
            AuditLog(
                org_id=user.org_id,
                user_id=user.id,
                action="import",
                entity="crm_client",
                meta={"created": len(new), "skipped": len(skipped)},
            )
        )
        db.commit()
    return ImportReportOut(
        dry_run=dry_run,
        total=len(results),
        created=0 if dry_run else len(new),
        errors=errors,
        ignored_columns=ignored,
        skipped=skipped,
    )
