"""What Pilao knows of the companies that can answer a request (ADR-095): where they are, what
they do, the works they already did. Read for every company at once, on an unscoped session."""

import uuid
from collections import Counter, defaultdict
from collections.abc import Sequence
from datetime import UTC, date, datetime, timedelta
from typing import Any

from sqlalchemy import any_, func, literal, or_, select
from sqlalchemy.orm import Session

from app.db.models import (
    Bid,
    CompanyProfile,
    CompanyReference,
    CrmClient,
    CrmContract,
    Organization,
    ProductivityRate,
    Quote,
    RequestOffer,
    RequestSettings,
    User,
)
from app.domain import towns
from app.domain.client_request import Need, place_kind
from app.domain.request_fit import Cadence, Candidate, Catalogue, KnownService, PastLine
from app.services import vault
from app.services.pricing import rates_of, services_of

RADIUS_KM = 30  # until the company says otherwise
RECENT = timedelta(days=30)
PAST_QUOTES, PAST_LINES = 60, 80
PAPERS = (
    frozenset({"insurance_rc_pro"}),
    frozenset({"urssaf_vigilance"}),
    frozenset({"kbis", "rne_certificate"}),
)


def town_of(org: Organization) -> towns.Town | None:
    """Its town; the first one of its postal code when the name is not recognised."""
    there = towns.at(org.postal_code)
    return towns.find(org.postal_code, org.city) or (there[0] if there else None)


def address_of(db: Session, org: Organization) -> str | None:
    """Where Pilao writes to a company: its address, else its first administrator."""
    if org.contact_email:
        return org.contact_email
    admins = select(User.email).where(User.org_id == org.id, User.role == "org_admin")
    return db.scalars(admins.order_by(User.created_at)).first()


def works_of(db: Session, org_ids: Sequence[uuid.UUID]) -> dict[uuid.UUID, list[str]]:
    """The works of each company, in words: its accepted quotes, the contracts that come from
    none of them, the references of its profile."""
    title = func.coalesce(Quote.title, Bid.title, "")
    who = func.coalesce(CrmClient.name, Bid.buyer_name, "")
    quoted = (
        select(Quote.org_id, title, who)
        .outerjoin(CrmClient, CrmClient.id == Quote.client_id)
        .outerjoin(Bid, Bid.id == Quote.bid_id)
        .where(Quote.org_id.in_(org_ids), Quote.stage == "accepted")
    )
    contracts = (
        select(CrmContract.org_id, CrmContract.title, CrmClient.name)
        .join(CrmClient, CrmClient.id == CrmContract.client_id)
        .where(CrmContract.org_id.in_(org_ids), CrmContract.quote_id.is_(None))
    )
    references = select(
        CompanyReference.org_id, CompanyReference.title, CompanyReference.client_name
    ).where(CompanyReference.org_id.in_(org_ids))
    out: dict[uuid.UUID, list[str]] = defaultdict(list)
    for query in (quoted, contracts, references):
        for org_id, what, whom in db.execute(query):
            out[org_id].append(f"{what} {whom}")
    return out


def place_of(request_text: str, need: Need) -> str | None:
    return place_kind(" ".join([need.title, request_text, *need.details]))


def similar(works: Sequence[str], place: str | None) -> int:
    return sum(place_kind(w) == place for w in works) if place is not None else 0


def candidates(
    db: Session, trade: str, place: str | None, without: Sequence[uuid.UUID], now: datetime
) -> list[Candidate]:
    """Every company that takes requests in this trade; ``domain.request_fit`` chooses."""
    rows = db.execute(
        select(Organization, CompanyProfile.trades, RequestSettings.radius_km)
        .join(CompanyProfile, CompanyProfile.org_id == Organization.id)
        .outerjoin(RequestSettings, RequestSettings.org_id == Organization.id)
        .where(
            literal("crm") == any_(Organization.modules),
            literal("demandes") == any_(Organization.modules),
            Organization.suspended_at.is_(None),
            literal(trade) == any_(CompanyProfile.trades),
            or_(RequestSettings.id.is_(None), RequestSettings.paused.is_(False)),
            Organization.id.not_in(without),
        )
        .order_by(Organization.created_at)
    ).all()
    ids = [org.id for org, _, _ in rows]
    works = works_of(db, ids)
    recent = Counter(
        db.scalars(
            select(RequestOffer.org_id).where(
                RequestOffer.org_id.in_(ids), RequestOffer.created_at > now - RECENT
            )
        )
    )
    return [
        Candidate(
            key=org.id,
            town=town_of(org),
            department=(org.department or "").strip() or None,
            radius_km=radius or RADIUS_KM,
            trades=frozenset(trades),
            similar=similar(works.get(org.id, []), place),
            recent=recent[org.id],
        )
        for org, trades, radius in rows
    ]


def facts_of(
    db: Session, org: Organization, km: float | None, place: str | None, today: date | None = None
) -> dict[str, Any]:
    """What the client's page ranks a company on, as it is today (its session)."""
    works = works_of(db, [org.id]).get(org.id, [])
    today = today or datetime.now(UTC).date()
    have = {d.kind for d in vault.usable_documents(db, org, today)}
    return {
        "km": km,
        "place": place,
        "similar": similar(works, place),
        "works": len(works),
        "papers": sum(bool(have & kinds) for kinds in PAPERS),
    }


def _past(db: Session) -> dict[str, PastLine]:
    """The lines of the company's quotes, the accepted ones first, then the most recent; the
    same work at the same price once."""
    quotes = db.execute(
        select(Quote, func.coalesce(CrmClient.name, Bid.buyer_name, ""))
        .outerjoin(CrmClient, CrmClient.id == Quote.client_id)
        .outerjoin(Bid, Bid.id == Quote.bid_id)
        .where(Quote.stage.in_(("accepted", "sent")))
        .order_by((Quote.stage == "accepted").desc(), Quote.created_at.desc())
        .limit(PAST_QUOTES)
    ).all()
    seen: set[tuple[str, str, int]] = set()
    out: dict[str, PastLine] = {}
    for quote, _ in quotes:
        for line in quote.added_lines:
            price = int(line["price_cents"])
            key = (str(line["label"]).casefold(), str(line["unit"]), price)
            if price <= 0 or key in seen or len(out) >= PAST_LINES:
                continue
            seen.add(key)
            out[f"D{len(out) + 1}"] = PastLine(
                line["label"], line["unit"], price, quote.number, quote.stage == "accepted"
            )
    return out


def catalogue_of(db: Session, org_id: uuid.UUID) -> Catalogue:
    """What the company has to make a price with (its session)."""
    cadences = db.scalars(select(ProductivityRate).order_by(ProductivityRate.position)).all()
    return Catalogue(
        hourly_rate_cents=rates_of(db, org_id).hourly_rate_cents,
        cadences={f"C{i}": Cadence(c.name, c.m2_per_hour) for i, c in enumerate(cadences, start=1)},
        services={
            f"P{i}": KnownService(s.name, s.unit, s.price_cents)
            for i, s in enumerate(services_of(db, org_id), start=1)
        },
        past=_past(db),
    )
