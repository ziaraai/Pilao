"""The award notices of the BOAMP, and the buyer of any notice (ADR-096).

Four shapes are met in « donnees » (docs/07 §1), read on real notices on 27/12:
* since 2024, European awards are eForms: a result per lot points to the winning offer, the
  offer to a party, the party to one or several companies;
* before, the older European form: one « DECISION » per lot;
* national awards (FNSimple, MAPA) are written in words. Those of one publisher always follow
  the same lines and are read; the others are shown as written, never interpreted.

Nothing here raises: an odd notice gives no award.
"""

import html
import json
import re
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date
from typing import Any

from app.domain.past_awards import Award, Winner, clean_title
from app.domain.places import department_of
from app.integrations.boamp_donnees import _amount, _get, _list, _text
from app.schemas.auth import siret_ok

MIN_AMOUNT_EUR = 500  # « 0 », « 1 »: typed to go on, not an amount
FIRST_YEAR = 2005  # eForms carry « 2000-01-01 » when nobody typed the date
UNIT_MONTHS = {"MONTH": 1.0, "YEAR": 12.0, "DAY": 1 / 30.4, "WEEK": 7 / 30.4}
NOTE_CHARS = 600


@dataclass(frozen=True)
class Buyer:
    siret: str | None = None
    name: str | None = None
    department: str | None = None


def _root(record: dict[str, Any]) -> dict[str, Any]:
    raw = record.get("donnees")
    try:
        data = json.loads(raw) if isinstance(raw, str) else raw
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def _notice(data: dict[str, Any]) -> dict[str, Any]:
    """The eForms tree, else {}."""
    eforms = data.get("EFORMS")
    trees = eforms.values() if isinstance(eforms, dict) else []
    return next((t for t in trees if isinstance(t, dict)), {})


def _siret(value: Any) -> str | None:
    digits = re.sub(r"\D", "", _text(value) or "")
    return digits if siret_ok(digits) else None


def _day(value: Any) -> date | None:
    try:
        day = date.fromisoformat((_text(value) or "")[:10])
    except ValueError:
        return None
    return day if day.year >= FIRST_YEAR else None


def _money(value: Any) -> int | None:
    if isinstance(value, dict) and value.get("@currencyID", value.get("@DEVISE", "EUR")) != "EUR":
        return None
    amount = _amount(value)
    return round(amount * 100) if amount is not None and amount >= MIN_AMOUNT_EUR else None


def _count(value: Any) -> int | None:
    text = _text(value) or ""
    return int(text) if re.fullmatch(r"\d{1,4}", text) and int(text) > 0 else None


# ---------- the buyer -----------------------------------------------------------------------


def _companies(notice: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """The organizations of an eForms notice, by the number the rest of it uses."""
    found: dict[str, dict[str, Any]] = {}
    for extension in _list(_get(notice, "ext:UBLExtensions", "ext:UBLExtension")):
        content = _get(extension, "ext:ExtensionContent", "efext:EformsExtension")
        for org in _list(_get(content, "efac:Organizations", "efac:Organization")):
            company = _get(org, "efac:Company")
            for ident in _list(_get(company, "cac:PartyIdentification")):
                ref = _text(_get(ident, "cbc:ID"))
                if ref and isinstance(company, dict):
                    found[ref] = company
    return found


def read_buyer(record: dict[str, Any]) -> Buyer:
    data = _root(record)
    name = _text(record.get("nomacheteur"))
    name = html.unescape(name) if name else None
    notice = _notice(data)
    if notice:
        party = _get(notice, "cac:ContractingParty", "cac:Party", "cac:PartyIdentification")
        company = _companies(notice).get(_text(_get(party, "cbc:ID")) or "")
        return Buyer(
            _siret(_get(company, "cac:PartyLegalEntity", "cbc:CompanyID")),
            name or _text(_get(company, "cac:PartyName", "cbc:Name")),
            department_of(_text(_get(company, "cac:PostalAddress", "cbc:PostalZone"))),
        )
    old = _get(data, "IDENTITE")
    if isinstance(old, dict):
        return Buyer(
            _siret(old.get("CODE_IDENT_NATIONAL")),
            name or _text(old.get("DENOMINATION")),
            department_of(_text(old.get("CP"))),
        )
    form = next((v for v in data.values() if isinstance(v, dict)), {})
    body = _get(form, "organisme")
    said = _text(_get(body, "nomOfficiel")) or _text(_get(body, "acheteurPublic"))
    return Buyer(
        _siret(_get(body, "codeIdentificationNational")),
        name or (html.unescape(said) if said else None),
        department_of(_text(_get(body, "cp")) or _text(_get(body, "adr", "cp"))),
    )


# ---------- the awards ------------------------------------------------------------------------


def read_awards(record: dict[str, Any]) -> list[Award]:
    data = _root(record)
    try:
        if notice := _notice(data):
            found = list(_eforms(notice))
        elif isinstance(data.get("ATTRIBUTION"), dict):
            found = list(_older(data))
        else:
            found = list(_national(data))
    except (AttributeError, TypeError, ValueError, KeyError):  # a shape never met
        return []
    idweb = _text(record.get("idweb")) or ""
    published = _day(record.get("dateparution"))
    title = _text(record.get("objet")) or ""
    url = _text(record.get("url_avis")) or f"https://www.boamp.fr/pages/avis/?q=idweb:{idweb}"
    return [
        Award(
            source="boamp",
            reference=idweb,
            title=clean_title(html.unescape(one.title or title)),
            signed_on=one.day or published,
            by_notice=one.day is None,
            months=one.months,
            amount_cents=one.amount_cents,
            ceiling=one.ceiling,
            offers=one.offers,
            winners=one.winners,
            lot=one.lot,
            url=url,
            note=one.note,
        )
        for one in found
        if one.title or title
    ]


@dataclass(frozen=True)
class _Line:
    title: str | None = None
    lot: str | None = None
    day: date | None = None
    months: int | None = None
    amount_cents: int | None = None
    ceiling: bool = False
    offers: int | None = None
    winners: tuple[Winner, ...] = ()
    note: str | None = None


def _months(project: Any) -> int | None:
    period = _get(project, "cac:PlannedPeriod")
    measure = _get(period, "cbc:DurationMeasure")
    value = _amount(measure)
    if value is not None:
        unit = measure.get("@unitCode", "MONTH") if isinstance(measure, dict) else "MONTH"
        months = round(value * UNIT_MONTHS.get(str(unit), 0))
    else:
        start, end = _day(_get(period, "cbc:StartDate")), _day(_get(period, "cbc:EndDate"))
        months = round((end - start).days / 30.4) if start and end else 0
    return months if 1 <= months <= 240 else None


def _refs(value: Any) -> list[str]:
    return [ref for v in _list(value) if (ref := _text(_get(v, "cbc:ID")))]


def _eforms(notice: dict[str, Any]) -> Iterator[_Line]:
    extensions = _list(_get(notice, "ext:UBLExtensions", "ext:UBLExtension"))
    contents = [_get(e, "ext:ExtensionContent", "efext:EformsExtension") for e in extensions]
    result = next((r for c in contents if (r := _get(c, "efac:NoticeResult"))), None)
    if result is None:
        return

    def by_id(key: str) -> dict[str, Any]:
        return {ref: v for v in _list(_get(result, key)) for ref in _refs(v)[:1]}

    offers, parties = by_id("efac:LotTender"), by_id("efac:TenderingParty")
    contracts, companies = by_id("efac:SettledContract"), _companies(notice)
    lots = {
        ref: _get(v, "cac:ProcurementProject")
        for v in _list(notice.get("cac:ProcurementProjectLot"))
        for ref in _refs(v)[:1]
    }
    for one in _list(_get(result, "efac:LotResult")):
        if _text(_get(one, "cbc:TenderResultCode")) != "selec-w":
            continue  # no winner for this lot
        signed = [contracts[r] for r in _refs(_get(one, "efac:SettledContract")) if r in contracts]
        won = [ref for c in signed for ref in _refs(_get(c, "efac:LotTender"))]
        entered = _refs(_get(one, "efac:LotTender"))
        kept = [offers[r] for r in entered if r in offers and (not won or r in won)]
        winners: dict[str, Winner] = {}
        for offer in kept:
            party = parties.get(_text(_get(offer, "efac:TenderingParty", "cbc:ID")) or "")
            for ref in _refs(_get(party, "efac:Tenderer")):
                company = companies.get(ref)
                name = _text(_get(company, "cac:PartyName", "cbc:Name"))
                if name:
                    number = _siret(_get(company, "cac:PartyLegalEntity", "cbc:CompanyID"))
                    winners[ref] = Winner(name, number)
        amounts = [_money(_get(o, "cac:LegalMonetaryTotal", "cbc:PayableAmount")) for o in kept]
        amount = amounts[0] if len(amounts) == 1 else None
        ceiling = None
        if amount is None:
            ceiling = _money(_get(one, "efac:FrameworkAgreementValues", "cbc:MaximumValueAmount"))
        ref = _text(_get(one, "efac:TenderLot", "cbc:ID")) or ""
        project = lots.get(ref)
        days = [_day(_get(c, "cbc:IssueDate")) or _day(_get(c, "cbc:AwardDate")) for c in signed]
        yield _Line(
            title=_text(_get(project, "cbc:Name")),
            lot=re.sub(r"^LOT-0*", "", ref) or None if len(lots) > 1 else None,
            day=next((d for d in days if d), None),
            months=_months(project),
            amount_cents=amount or ceiling,
            ceiling=amount is None and ceiling is not None,
            offers=_offers(one),
            winners=tuple(winners.values()),
        )


def _offers(result: Any) -> int | None:
    """The number of offers: « tenders » counts them all, the others are parts of it."""
    counts: dict[str, int] = {}
    for stat in _list(_get(result, "efac:ReceivedSubmissionsStatistics")):
        number = _count(_get(stat, "efbc:StatisticsNumeric"))
        if number is not None:
            counts[_text(_get(stat, "efbc:StatisticsCode")) or ""] = number
    return counts.get("tenders") or max(counts.values(), default=None)


def _older(data: dict[str, Any]) -> Iterator[_Line]:
    for one in _list(_get(data, "ATTRIBUTION", "DECISION")):
        said = _get(one, "RENSEIGNEMENT")
        names = [_text(_get(t, "DENOMINATION")) for t in _list(_get(one, "TITULAIRE"))]
        if not any(names):
            continue
        yield _Line(
            title=_text(_get(one, "INTITULE")) or _text(_get(data, "OBJET", "TITRE_MARCHE")),
            lot=_text(_get(one, "NUM_LOT")),
            day=_day(_get(said, "DATE_ATTRIBUTION")),
            amount_cents=_money(_get(said, "MONTANT")),
            offers=_count(_get(said, "NB_OFFRE_RECU")),
            winners=tuple(Winner(n) for n in names if n),
        )


_WRITTEN = re.compile(
    r"^Nombre d'offres reçues : (?P<offers>\d+)\s*\n"
    r"Date d'attribution : (?P<day>\d\d)/(?P<month>\d\d)/(?P<year>\d\d)\s*\n"
    r"Marché n° : [^\n]*\n"
    r"(?P<name>[^,\n]{2,120}), [^\n]*\n"
    r"Montant Ht\s*: (?P<amount>[\d   ]+,\d\d) Euros\s*$",
    re.IGNORECASE,
)


def _national(data: dict[str, Any]) -> Iterator[_Line]:
    form = next((v for v in data.values() if isinstance(v, dict)), {})
    award = _get(form, "attribution")
    text = _text(_get(award, "attributionMarche"))
    if not text:
        return
    text = html.unescape(text)
    title = _text(_get(award, "natureMarche", "intitule"))
    if found := _WRITTEN.match(text.strip()):
        yield _Line(
            title=title,
            day=_day(f"20{found['year']}-{found['month']}-{found['day']}"),
            amount_cents=_money(found["amount"]),
            offers=_count(found["offers"]),
            winners=(Winner(" ".join(found["name"].split())),),
        )
    else:
        yield _Line(title=title, note=text.strip()[:NOTE_CHARS])
