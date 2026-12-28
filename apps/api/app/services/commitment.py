"""The buyer's « acte d'engagement » of a dossier, filled (ADR-098).

The acts are found in the latest DCE; each one is filled on demand with the profile, the price
file of its lot and the answers of the dossier, like DC1 and DC2. The buyer's own file is written
in, its text never changes. An act that holds an amount is a price file for the accounts that do
not see the prices.
"""

import logging
import uuid
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from typing import Literal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import ApiError
from app.db.models import (
    AuditLog,
    Bid,
    DceFile,
    DceVersion,
    File,
    GeneratedDocument,
    Organization,
    PriceSheet,
    User,
)
from app.domain.commitment import EXTENSIONS, LOT, act_lot, is_act, lots_in
from app.domain.company import vat_number
from app.domain.crm_billing import needs_capital
from app.domain.memoir_checks import marker_key
from app.exports.commitment_fill import Facts, FilledAct, Price, fill, is_pdf, money, notes
from app.exports.commitment_read import NothingToFill
from app.exports.dc_forms import CANDIDACY
from app.services import bid_facts, file_view, pricing
from app.services.crm_billing_settings import settings_row
from app.services.documents import DOCX_MIME, PDF_MIME, save_file
from app.storage.objects import ObjectStorage

logger = logging.getLogger("pilao.commitment")
KIND = "commitment"
LABEL = "Acte d'engagement"
EVERY_LOT = "pour tous les lots"  # the words of the box of DC1
UNREADABLE = (
    "Pilao ne reconnaît pas les cases de cet acte d'engagement : ouvrez le fichier de "
    "l'acheteur et remplissez-le à la main."
)
PriceState = Literal["no_file", "to_price", "no_total", "several", "ready"]


# ---------- the acts of the DCE -------------------------------------------------------------


def _name(path: str) -> str:
    return path.rsplit("/", 1)[-1]


def current_files(db: Session, bid: Bid) -> list[DceFile]:
    """The files of the latest DCE."""
    latest = (
        select(DceVersion.id)
        .where(DceVersion.bid_id == bid.id, DceVersion.status == "ready")
        .order_by(DceVersion.version.desc())
        .limit(1)
    )
    files = select(DceFile).where(DceFile.dce_version_id == latest.scalar_subquery())
    return list(db.scalars(files.order_by(DceFile.path)))


def acts_of(db: Session, bid: Bid) -> list[DceFile]:
    """The acts of the latest DCE, the Word one before its PDF twin, the ones of the lots of the
    dossier first."""
    found = [
        f
        for f in current_files(db, bid)
        if is_act(f.path, f.detected_kind, f.kind_source, f.kind_confirmed)
    ]
    best: dict[str, DceFile] = {}
    for f in sorted(found, key=lambda f: EXTENSIONS.index(f.path.rsplit(".", 1)[-1].lower())):
        best.setdefault(f.path.rsplit(".", 1)[0].lower(), f)

    def rank(f: DceFile) -> tuple[bool, int, str]:
        return other_lot(bid, f), int(act_lot(f.path) or 0), f.path

    return sorted(best.values(), key=rank)


def _lot_words(bid: Bid) -> str:
    """What the company said of its lots: the boxes of DC1, its answer, or the dossier."""
    said = bid.document_answers
    candidacy = said.get(marker_key(CANDIDACY)) or ""
    named = "\n".join(x for x in candidacy.split("\n") if lots_in(x))
    return named or said.get(marker_key(LOT)) or bid.lot_label or ""


def wanted_lots(bid: Bid) -> frozenset[str]:
    if EVERY_LOT in (bid.document_answers.get(marker_key(CANDIDACY)) or "").split("\n"):
        return frozenset({"*"})
    return lots_in(_lot_words(bid))


def other_lot(bid: Bid, act: DceFile) -> bool:
    """The act of a lot the company does not answer."""
    own, wanted = act_lot(act.path), wanted_lots(bid)
    return own is not None and bool(wanted) and not {own, "*"} & wanted


def made(
    db: Session, bid: Bid, acts: list[DceFile] | None = None
) -> dict[uuid.UUID, GeneratedDocument]:
    """The latest document of each act of the current DCE, by its file; the same file, given
    again with a new version, keeps its own."""
    if acts is None:
        kept = select(GeneratedDocument.id).where(
            GeneratedDocument.bid_id == bid.id, GeneratedDocument.kind == KIND
        )
        if db.scalar(kept.limit(1)) is None:  # most dossiers: nothing more to read
            return {}
        acts = acts_of(db, bid)
    rows = db.execute(
        select(GeneratedDocument, DceFile)
        .join(DceFile, DceFile.id == GeneratedDocument.dce_file_id)
        .where(
            GeneratedDocument.bid_id == bid.id,
            GeneratedDocument.kind == KIND,
            GeneratedDocument.status == "ready",
        )
        .order_by(GeneratedDocument.created_at.desc())
    ).all()
    out: dict[uuid.UUID, GeneratedDocument] = {}
    for act in acts:
        for doc, source in rows:
            if source.id == act.id or (source.path, source.sha256) == (act.path, act.sha256):
                out[act.id] = doc
                break
    return out


def made_acts(db: Session, bid: Bid) -> list[tuple[DceFile, GeneratedDocument]]:
    acts = acts_of(db, bid)
    docs = made(db, bid, acts)
    return [(act, docs[act.id]) for act in acts if act.id in docs]


# ---------- its amount ----------------------------------------------------------------------


@dataclass(frozen=True)
class Offer:
    """The total of the price file of an act, or why there is none."""

    state: PriceState
    ht_cents: int | None = None
    file: str | None = None  # its name; several: all of them


def offer_of(db: Session, bid: Bid, act: DceFile) -> Offer:
    own = act_lot(act.path)
    lots = frozenset({own}) if own else wanted_lots(bid)
    files = [
        f
        for f in pricing.shown_price_files(db, bid)
        if (lot := act_lot(f.path)) is None or not lots or {lot, "*"} & lots
    ]
    if own is not None and (exact := [f for f in files if act_lot(f.path) == own]):
        files = exact
    totals = [f for f in files if f.detected_kind != "bpu"] or files
    if not totals:
        return Offer("no_file")
    names = ", ".join(_name(f.path) for f in totals)
    if len(totals) > 1:
        return Offer("several", None, names)
    sheet = db.scalars(
        select(PriceSheet).where(
            PriceSheet.dce_file_id == totals[0].id, PriceSheet.status == "ready"
        )
    ).first()
    if sheet is None:
        return Offer("to_price", None, names)
    lines, priced = pricing.priced_sheet(db, sheet)
    if priced.missing_count or not any(p.price_cents for p in priced.lines):
        return Offer("to_price", None, names)
    options = {ln.id for ln in lines if ln.option}
    counted = [p for p in priced.lines if p.source != "excluded" and p.id not in options]
    if not priced.total_cents or any(p.total_cents is None for p in counted):
        return Offer("no_total", None, names)
    return Offer("ready", priced.total_cents, names)


_WHY: dict[PriceState, Callable[[Offer], str]] = {
    "no_file": lambda o: "Ce DCE n'a pas de fichier de prix pour cet acte.",
    "to_price": lambda o: (
        f"Finissez l'étape Prix ({o.file}) : le montant s'écrira ensuite dans l'acte."
    ),
    "no_total": lambda o: (
        f"Des lignes de {o.file} n'ont pas de quantité : Pilao ne peut pas faire le total."
    ),
    "several": lambda o: f"Plusieurs fichiers de prix ({o.file}) : Pilao ne sait pas lequel suivre.",
}


@dataclass(frozen=True)
class Amount:
    state: Literal["same", "gap", "no_file", "to_price", "no_total", "several"]
    act_ht_cents: int | None
    price_ht_cents: int | None
    price_file: str | None
    note: str | None


def amount_of(db: Session, bid: Bid, act: DceFile, doc: GeneratedDocument) -> Amount | None:
    """The amount written in the act against the one of the price file; None when this act asks
    none."""
    if not doc.meta.get("asks_amount"):
        return None
    return _against(db, bid, act, doc.meta.get("ht_cents"))


def _against(db: Session, bid: Bid, act: DceFile, ours: int | None) -> Amount:
    offer = offer_of(db, bid, act)
    if offer.ht_cents is None:
        why = _WHY[offer.state](offer)
        note = why if ours is not None else f"{why} Ou écrivez vous-même le montant HT."
        return Amount(offer.state, ours, None, offer.file, note)  # type: ignore[arg-type]
    if ours == offer.ht_cents:
        return Amount("same", ours, ours, offer.file, None)
    theirs = f"votre fichier de prix ({offer.file}) dit {money(offer.ht_cents)} HT"
    note = (
        f"L'acte dit {money(ours)} HT, {theirs}."
        if ours is not None
        else f"Le montant n'est pas encore dans l'acte : {theirs}."
    )
    return Amount("gap", ours, offer.ht_cents, offer.file, note)


# ---------- filling -------------------------------------------------------------------------


def facts_of(
    db: Session, org: Organization, user_email: str | None, bid: Bid, act: DceFile
) -> Facts:
    billing = settings_row(db, org.id)
    own, said = act_lot(act.path), _lot_words(bid)
    lot = said or None
    if own is not None:
        lot = next((x for x in said.split("\n") if own in lots_in(x)), f"Lot {own}")
    offer = offer_of(db, bid, act)
    capital = billing.capital
    if capital is None and org.legal_form and not needs_capital(org.legal_form):
        capital = "Sans objet"  # a sole trader, an association
    return Facts(
        name=org.name,
        siret=org.siret,
        siren=org.siren,
        legal_form=org.legal_form,
        address_line=org.address_line,
        postal_code=org.postal_code,
        city=org.city,
        phone=org.phone,
        email=org.contact_email or user_email,
        naf=org.naf_code,
        vat_number=billing.vat_number or vat_number(org.siren),
        capital=capital,
        registry=billing.trade_registry,
        signatory_name=org.signatory_name,
        signatory_role=org.signatory_role,
        vat_bp=0 if billing.vat_regime == "franchise" else billing.quote_vat_bp,
        lot=lot,
        lots=frozenset({own}) if own else wanted_lots(bid),
        price=Price(offer.ht_cents, offer.file or "") if offer.ht_cents is not None else None,
        individual=_sole_trader(org.legal_form),
        answers=dict(bid.document_answers),
    )


def _sole_trader(legal_form: str | None) -> bool:
    said = (legal_form or "").lower().replace(".", "")
    return said.strip() == "ei" or any(
        word in said for word in ("individuel", "micro", "auto-entrepreneur", "autoentrepreneur")
    )


def filled(
    db: Session,
    org: Organization,
    user_email: str | None,
    bid: Bid,
    act: DceFile,
    storage: ObjectStorage,
) -> FilledAct:
    """The act as it would be today (not kept)."""
    record = db.get_one(File, act.file_id)
    try:
        data = file_view.as_writable(record, storage)
        return fill(data, facts_of(db, org, user_email, bid, act))
    except ApiError:
        raise
    except NothingToFill as exc:
        raise ApiError(422, "act_unreadable", UNREADABLE) from exc
    except Exception as exc:  # the file of a buyer: whatever is wrong in it, the person goes on
        logger.exception("could not fill the act %s", act.id)
        raise ApiError(422, "act_unreadable", UNREADABLE) from exc


@dataclass
class Joined:
    """The acts of the complete folder, made again as DC1 and DC2 are."""

    files: list[tuple[str, bytes]] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    priced: bool = False


def to_join(db: Session, bid: Bid) -> list[DceFile]:
    """The acts the company filled; none yet: the only one of its lots."""
    mine = [act for act in acts_of(db, bid) if not other_lot(bid, act)]
    docs = made(db, bid, mine)
    return [act for act in mine if act.id in docs] or (mine if len(mine) == 1 else [])


def joined(
    db: Session, org: Organization, creator: User | None, bid: Bid, storage: ObjectStorage
) -> Joined:
    out, acts = Joined(), to_join(db, bid)
    if not acts and acts_of(db, bid):
        out.notes.append(
            f"{LABEL} non joint : le DCE en a plusieurs, remplissez celui de votre lot dans "
            "l'étape Documents."
        )
    for act in acts:
        name = filled_name(act)
        try:
            one = filled(db, org, creator.email if creator else None, bid, act, storage)
        except ApiError as exc:
            out.notes.append(f"{LABEL} ({_name(act.path)}) non joint. {exc.message}")
            continue
        if one.ht_cents is not None and (creator is None or not creator.can_see_prices):
            out.notes.append(
                f"{LABEL} ({_name(act.path)}) non joint : il contient vos prix, que le compte qui "
                "a préparé ce dossier ne voit pas."
            )
            continue
        out.files.append((name, one.content))
        out.priced = out.priced or one.ht_cents is not None
        title = name.rsplit(".", 1)[0]
        if one.to_complete:
            out.notes.append(f"{title} : {len(one.to_complete)} point(s) à compléter.")
        amount = _against(db, bid, act, one.ht_cents) if one.asks_amount else None
        if amount is not None and amount.state == "gap":
            out.notes.append(f"{title} : {amount.note}")
        out.notes += [f"{title} : {note}" for note in notes(one)]
    return out


def filled_name(act: DceFile) -> str:
    """In PDF when the buyer gave a PDF, else in Word."""
    title, _, extension = _name(act.path).rpartition(".")
    return f"{title} - rempli.{'pdf' if extension.lower() == 'pdf' else 'docx'}"


def find(db: Session, bid: Bid, dce_file_id: uuid.UUID) -> DceFile:
    act = next((a for a in acts_of(db, bid) if a.id == dce_file_id), None)
    if act is None:
        raise ApiError(404, "not_found", "Acte d'engagement introuvable dans ce DCE.")
    return act


def generate(
    db: Session, org: Organization, user: User, bid: Bid, act: DceFile, storage: ObjectStorage
) -> GeneratedDocument:
    out = filled(db, org, user.email, bid, act, storage)
    doc = GeneratedDocument(
        id=uuid.uuid4(),
        org_id=org.id,
        bid_id=bid.id,
        dce_file_id=act.id,
        kind=KIND,
        status="pending",
        to_complete=out.to_complete,
        meta={
            "lines": [asdict(line) for line in out.lines],
            "notes": notes(out),
            "asks_amount": out.asks_amount,
            "ht_cents": out.ht_cents,
            "priced": out.ht_cents is not None,
        },
        created_by=user.id,
    )
    db.add(doc)
    db.add(AuditLog(user_id=user.id, action="generate", entity="document", entity_id=doc.id))
    bid_facts.begun(bid)
    db.flush()
    mime, extension = (PDF_MIME, "pdf") if is_pdf(out.content) else (DOCX_MIME, "docx")
    save_file(db, org, doc, out.content, filled_name(act), mime, extension, storage)
    return doc
