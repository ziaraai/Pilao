"""The Prix step filled by what the person says (ADR-084): hours, prices, rates, the hours
proposed from the surfaces, the buyer's file, the quote of a consultation. The services of the
screen write and count; a price or a time comes from the person, their profile or the proposal.
A paid reading nobody ordered is asked first; once it is over, ``talk.resume`` gives the same
order again and it goes on."""

import uuid
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Any

from app.core.errors import ApiError
from app.db.models import Bid
from app.domain import draft_lines as dl
from app.domain.assistant import euros, percent, said_words
from app.domain.crm import matches
from app.domain.crm_billing import round_cents
from app.domain.surface_hours import line_refs
from app.schemas.assistant import CardOut, ToolOut
from app.schemas.pricing import (
    EntryIn,
    PriceFileOut,
    PriceLineOut,
    PricesOut,
    RatesIn,
    SheetUpdateIn,
)
from app.schemas.surfaces import CadenceIn, CadencesIn
from app.services import credits, pricing, quotes, surface_estimates, surfaces
from app.services.assistant import consent, deeds
from app.services.assistant.arguments import HoursLine, TenderPrices
from app.services.assistant.asker import Asker
from app.services.assistant.dossier import cards_of, dossier_of, file_name
from app.services.assistant.drafts import priced_line
from app.services.assistant.facts import credits_spent, quantity, said, unit_price
from app.services.assistant.records import again, card

TOOL = "price_tender"
ACTION = "assistant_prices"  # in the company's journal: what was typed before, and after
UNDONE = "assistant_prices_undone"
SHOWN = 6  # lines told one by one
READINGS = ("read", "read_surfaces")  # over when the order goes on

WHICH = "Pour quel dossier ?"
NO_FILE = "Il n'y a pas de fichier de prix (BPU, DPGF, DQE) dans le DCE de ce dossier."
NOT_READABLE = "Ce fichier de prix est un scan sans texte : il se remplit à la main."
READING = "Le fichier de prix se lit : une minute ou deux. Pilao continue ici dès qu'il est lu."
SURFACES_READING = "Les surfaces du DCE se lisent. Pilao continue ici dès qu'elles sont lues."
RATE = "Quel est votre taux horaire HT ? Il donne le prix de ces heures."
_SURCHARGES = {"night": "de nuit", "sunday": "du dimanche", "holiday": "des jours fériés"}


class _Stop(Exception):
    """A question, or what cannot be done: nothing more is written."""

    def __init__(self, text: str, key: str = "a_demander") -> None:
        super().__init__(text)
        self.key = key


def _no(text: str) -> _Stop:
    return _Stop(text, "probleme")


@dataclass
class _Row:
    """A line to price, once for the twin files that hold it."""

    sheet: uuid.UUID
    line: PriceLineOut


@dataclass
class _Work:
    """What this order did so far, and what the answer shows."""

    told: list[str] = field(default_factory=list)
    follows: list[uuid.UUID] = field(default_factory=list)
    more: dict[str, Any] = field(default_factory=dict)
    screen: str | None = None
    cards: list[CardOut] = field(default_factory=list)


# ---------- the files and their lines ------------------------------------------------------


def _ready(out: PricesOut) -> list[PriceFileOut]:
    return [f for f in out.files if f.sheet is not None and f.sheet.status == "ready"]


def _rows(out: PricesOut, aside: set[str] | None = None) -> list[_Row]:
    """The lines the company prices; ``aside``: the rubriques set aside from now on."""
    rows, seen = [], set()
    for f in _ready(out):
        assert f.sheet is not None
        refs = line_refs(f.sheet.lines)
        left_out = set(f.sheet.excluded_sections) if aside is None else aside
        for line in f.sheet.lines:
            if line.section not in left_out and refs[line.id] not in seen:
                seen.add(refs[line.id])
                rows.append(_Row(f.sheet.id, line))
    return rows


def _name(row: _Row, rows: Sequence[_Row]) -> str:
    """Its label, with its rubrique when another line has the same."""
    twins = [r for r in rows if r.line.label == row.line.label]
    section = row.line.section
    return f"{row.line.label} ({section})" if len(twins) > 1 and section else row.line.label


def _names(some: Sequence[_Row], rows: Sequence[_Row]) -> str:
    more = f", et {len(some) - SHOWN} autres" if len(some) > SHOWN else ""
    return ", ".join(_name(r, rows) for r in some[:SHOWN]) + more


def _unit(line: PriceLineOut) -> str:
    return line.unit or "unité"


def _sections(out: PricesOut) -> list[str]:
    found = [x.section for f in _ready(out) if f.sheet for x in f.sheet.lines if x.section]
    return list(dict.fromkeys(found))


def _section(words: str, sections: Sequence[str]) -> str:
    looked = said_words(words) or words
    found = [s for s in sections if matches(looked, [s])]
    if len(found) == 1:
        return found[0]
    listed = ", ".join(f"« {s} »" for s in (found or sections)[:SHOWN])
    if not listed:
        raise _no("Ce fichier de prix n'a pas de rubriques.")
    raise _Stop(f"« {words} » : quelle rubrique ? {listed}")


def _named(change: HoursLine, rows: list[_Row]) -> list[_Row]:
    """The line named, or all of them when all are."""
    pool = rows
    if change.section is not None:
        looked = said_words(change.section) or change.section
        pool = [r for r in rows if matches(looked, [r.line.section])]
    if dl.every(change.line):
        return [r for r in pool if not (r.line.hourly and change.price_euros is None)]
    ways = [
        dl.named(change.line, [{"label": label(r), "price_cents": 0} for r in pool])
        for label in _LABELS
    ]
    one = next((found for found in ways if len(found) == 1), None)
    if one is not None:
        return [pool[one[0]]]
    found = min((f for f in ways if f), key=len, default=[])
    if not found:
        raise _Stop(f"Aucune ligne « {change.line} » : laquelle ? {_names(rows, rows)}")
    raise _Stop(f"« {change.line} » : laquelle ? {_names([pool[n] for n in found], rows)}")


_LABELS: tuple[Callable[[_Row], str], ...] = (
    lambda r: f"{r.line.section} {r.line.label}",  # « gymnase A annuelle »
    lambda r: r.line.label,
)


def _entry(ask: Asker, change: HoursLine, row: _Row, rows: list[_Row]) -> EntryIn:
    if change.quantity is None or change.clear:
        return _priced(ask, change, row, rows)
    if ask.told(change.quantity) is None:
        raise _Stop(_how_many(row, rows))
    known = row.line
    if change.hours is None and change.price_euros is None and not change.proposed:
        typed = known.price_cents if known.source == "price" else None
        entry = EntryIn(hours=known.hours, price_cents=typed)  # only the quantity is said
    else:
        entry = _priced(ask, change, row, rows)
    return EntryIn(
        **entry.model_dump(exclude={"quantity"}), quantity=format(change.quantity.normalize(), "f")
    )


def _how_many(row: _Row, rows: list[_Row]) -> str:
    return f"{_name(row, rows)} : quelle quantité, en {_unit(row.line)} ?"


def _priced(ask: Asker, change: HoursLine, row: _Row, rows: list[_Row]) -> EntryIn:
    name, unit = f"« {_name(row, rows)} »", _unit(row.line)
    if change.clear:
        return EntryIn()
    if change.price_euros is not None:
        if ask.told(change.price_euros) is None:
            raise _Stop(f"{name} : quel prix HT par {unit} ?")
        return EntryIn(price_cents=round_cents(change.price_euros * 100))
    if change.hours is not None:
        if row.line.hourly:
            raise _Stop(f"{name} est au prix de l'heure : quel prix par heure ?")
        if ask.told_hours(change.hours) is None:
            raise _Stop(f"{name} : combien d'heures par {unit} ?")
        return EntryIn(hours=format(change.hours.normalize(), "f"))
    if change.proposed:
        known = row.line.estimate
        if known is None or known.hours is None:
            why = f" Il manque : {', '.join(known.missing)}." if known and known.missing else ""
            raise _no(f"Aucune heure proposée pour {name}.{why}")
        return EntryIn(hours=known.hours)
    raise _Stop(f"{name} : combien d'heures par {unit}, ou quel prix ?")


def _line_told(row: _Row, before: PriceLineOut, rows: list[_Row]) -> str:
    def values(line: PriceLineOut) -> str:
        if line.price_cents is None:
            return f"{quantity(line.hours)} h par {_unit(line)}" if line.hours else "sans prix"
        if line.source == "hours" and line.hours:
            price = euros(line.price_cents)
            return f"{quantity(line.hours)} h par {_unit(line)}, soit {price}"
        return unit_price(line.price_cents, _unit(line))

    was = "" if before.price_cents is None else f" (avant : {values(before)})"
    return f"{_name(row, rows)} : {values(row.line)}{was}"


# ---------- the readings (paid) ------------------------------------------------------------


def _file(out: PricesOut, words: str | None, among: list[PriceFileOut]) -> PriceFileOut:
    named = [f for f in among if words is None or matches(said_words(words) or words, [f.path])]
    if len(named) == 1:
        return named[0]
    names = ", ".join(file_name(f.path) for f in named or among)
    raise _Stop(f"Quel fichier de prix : {names} ?")


def _allowed(ask: Asker, wording: str, *deed: object) -> None:
    waits = consent.first(ask, wording, *deed)
    if waits is not None:
        raise _Waits(waits)


class _Waits(Exception):
    """Nothing is done before the person's « oui »."""

    def __init__(self, out: ToolOut) -> None:
        super().__init__()
        self.out = out


def _read_file(ask: Asker, bid: Bid, out: PricesOut, args: TenderPrices, work: _Work) -> bool:
    """The reading of the price file, when it is ordered or needed. False: the order goes on."""
    ordered = args.step == "read"
    ready = _ready(out)
    under_way = [f.sheet for f in out.files if f.sheet and f.sheet.status == "reading"]
    if under_way and (ordered or not ready):
        work.told.append(READING)
        work.follows += [s.id for s in under_way]
        return True
    if ready and not ordered:
        return False
    readable = [f for f in out.files if f.readable]
    if not readable:
        raise _no(NOT_READABLE)
    new = [f for f in readable if f not in ready]
    file = _file(out, args.file, new or readable)
    name = file_name(file.path)
    free = pricing.read_included(ask.db, bid)
    price = "gratuit" if free else credits_spent(ask, "price_read", spent=False)
    failed = f"{file.sheet.error} " if file.sheet and file.sheet.error else ""
    if not ordered or failed:
        text = f"{failed}Le fichier de prix « {name} » n'est pas lu ({price}). Je le lis ?"
        _allowed(ask, text, "read_prices", file.dce_file_id)
    elif not new:
        text = f"« {name} » est déjà lu. Je le relis ({price}) ?"
        _allowed(ask, text, "read_again", file.dce_file_id)
    sheet = pricing.start_read(ask.db, ask.user, bid, file.dce_file_id, ask.queue)
    if sheet.status == "error":
        raise _no(sheet.error or pricing.FAILED)
    work.told.append(READING)
    work.follows.append(sheet.id)
    if not free:
        work.more["credits"] = credits_spent(ask, "price_read")
    return True


def _read_surfaces(ask: Asker, bid: Bid, out: PricesOut, args: TenderPrices, work: _Work) -> bool:
    """The reading of the surfaces, when it is ordered or the proposals need it."""
    ordered, now = args.step == "read_surfaces", out.surfaces
    if not ordered and not args.proposed_hours:
        return False
    if now.status != "reading" and now.zones and not ordered:
        return False
    if now.status != "reading":
        price = credits_spent(ask, surfaces.ACTION, spent=False)
        failed = f"{now.error} " if now.error else ""
        if now.status == "ready":
            _allowed(ask, f"Les surfaces sont déjà lues. Je les relis ({price}) ?", "sf2", bid.id)
        elif not ordered or failed:
            text = f"{failed}Les surfaces du DCE ne sont pas lues ({price}). Je les lis ?"
            _allowed(ask, text, "surfaces", bid.id)
        started = surfaces.start_read(ask.db, ask.user, bid, ask.queue)
        if started.status == "error":
            raise _no(started.error or surfaces.FAILED)
        work.more["credits"] = credits_spent(ask, surfaces.ACTION)
    read = surface_estimates.read_of(ask.db, bid.id)
    assert read is not None
    work.told.append(SURFACES_READING)
    work.follows.append(read.id)
    return True


# ---------- the profile: the rates, the cadences --------------------------------------------


def _profile(ask: Asker, args: TenderPrices, work: _Work) -> None:
    """What serves every dossier, saved with the rest of the profile untouched."""
    changes: dict[str, int] = {}
    told: list[str] = []
    if args.rate_euros is not None:
        if ask.told(args.rate_euros) is None:
            raise _Stop(RATE)
        if args.in_profile:
            cents = changes["hourly_rate_cents"] = round_cents(args.rate_euros * 100)
            told.append(f"Taux horaire du profil : {euros(cents)}")
    for name, words in _SURCHARGES.items():
        rate = getattr(args, f"{name}_percent")
        if rate is not None and ask.told(rate) is None:
            raise _Stop(f"Quelle majoration {words}, en % ?")
        if rate is not None:
            changes[f"{name}_pct"] = round_cents(rate)
            told.append(f"Majoration {words} : {changes[f'{name}_pct']} %")
    if args.raise_percent is not None and ask.told(abs(args.raise_percent)) is None:
        raise _Stop("De combien de % faut-il changer les prix ?")
    for item in args.cadences:
        if ask.told(item.m2_per_hour) is None:
            raise _Stop(f"« {item.kind} » : combien de m² par heure ?")
    if changes:
        known = pricing.rates_out(ask.db, ask.org.id)
        pricing.save_rates(ask.db, ask.user, ask.org.id, RatesIn(**known.model_dump() | changes))
    if args.cadences:
        given = [CadenceIn(name=x.kind, m2_per_hour=x.m2_per_hour) for x in args.cadences]
        surface_estimates.add_cadences(ask.db, ask.user, ask.org.id, CadencesIn(cadences=given))
        shown = ", ".join(f"{x.kind} {quantity(x.m2_per_hour)} m² par heure" for x in args.cadences)
        told.append(f"Cadences du profil : {shown}")
    work.told += told  # once saved


# ---------- what is typed in the files -----------------------------------------------------


def _type(ask: Asker, bid: Bid, out: PricesOut, args: TenderPrices, work: _Work) -> None:
    """The lines, the rate, the rubriques: all of it checked, then saved."""
    sections = _sections(out)
    aside = {s for f in _ready(out) if f.sheet for s in f.sheet.excluded_sections}
    before_aside = set(aside)
    if args.set_aside is not None:
        aside.add(_section(args.set_aside, [s for s in sections if s not in aside]))
    if args.take_back is not None:
        aside.discard(_section(args.take_back, sorted(aside)))
    rows = _rows(out, aside)
    typed: dict[tuple[uuid.UUID, str], EntryIn] = {}
    for change in args.lines:
        for row in _named(change, rows):
            typed[row.sheet, row.line.id] = _entry(ask, change, row, rows)
    changed = list(typed)
    rates = _dossier_rates(out, args)
    if args.raise_percent:
        rates |= _raise(out, args, rows, typed, rates)
    for f in _ready(out):
        assert f.sheet is not None
        mine = {line: entry for (sheet, line), entry in typed.items() if sheet == f.sheet.id}
        own = {x.section for x in f.sheet.lines}
        left_out = [s for s in sections if s in aside and s in own]
        new_aside = left_out if aside != before_aside else None
        if mine or f.sheet.id in rates or new_aside is not None:
            data = SheetUpdateIn(
                entries=mine,
                rate_cents=rates.get(f.sheet.id),
                set_rate=f.sheet.id in rates,
                excluded_sections=new_aside,
            )
            sheet = pricing.get_sheet(ask.db, f.sheet.id)
            pricing.update_sheet(ask.db, ask.user, sheet, data)
    for words, some in (("Mis de côté", aside - before_aside), ("Repris", before_aside - aside)):
        work.told += [f"{words} : « {s} »" for s in sorted(some)]
    if args.raise_percent:
        way = "montés" if args.raise_percent > 0 else "baissés"
        rate = percent(round_cents(abs(args.raise_percent) * 100))
        work.told.append(f"Prix {way} de {rate}")
    if rates:
        now = _shared_rate(pricing.prices_for_bid(ask.db, bid))
        profile = args.profile_rate or args.in_profile
        words = "Ce dossier reprend le taux du profil" if profile else "Taux horaire de ce dossier"
        work.told.append(f"{words} : {euros(now)}" if now is not None else words)
    if changed:
        _tell_lines(ask, bid, rows, changed, work)


def _tell_lines(
    ask: Asker, bid: Bid, rows: list[_Row], changed: list[tuple[uuid.UUID, str]], work: _Work
) -> None:
    before = {(r.sheet, r.line.id): r.line for r in rows}
    after = _rows(pricing.prices_for_bid(ask.db, bid))
    mine = [r for r in after if (r.sheet, r.line.id) in changed]
    if len(mine) > SHOWN:
        work.told.append(f"{len(mine)} lignes remplies")
        return
    work.told += [_line_told(r, before[r.sheet, r.line.id], after) for r in mine]


def _shared_rate(out: PricesOut) -> int | None:
    sheets = [f.sheet for f in _ready(out) if f.sheet]
    own = next((s.rate_cents for s in sheets if s.rate_cents is not None), None)
    return own if own is not None else out.rates.hourly_rate_cents


def _dossier_rates(out: PricesOut, args: TenderPrices) -> dict[uuid.UUID, int | None]:
    """The rate of each file of this dossier, when it changes (None: the profile's)."""
    sheets = [f.sheet for f in _ready(out) if f.sheet]
    if args.profile_rate or args.in_profile:  # a rate of this dossier's own would hide it
        return {s.id: None for s in sheets if s.rate_cents is not None or args.profile_rate}
    if args.rate_euros is None:
        return {}
    return {s.id: round_cents(args.rate_euros * 100) for s in sheets}


def _raise(
    out: PricesOut,
    args: TenderPrices,
    rows: list[_Row],
    typed: dict[tuple[uuid.UUID, str], EntryIn],
    rates: dict[uuid.UUID, int | None],
) -> dict[uuid.UUID, int | None]:
    """Every price higher or lower: those typed, and the rate that gives the others, so that
    the hours stay as they are."""
    assert args.raise_percent is not None
    prices = 0
    for row in rows:
        key = (row.sheet, row.line.id)
        new = typed.get(key)
        typed_price = row.line.price_cents if row.line.source == "price" else None
        price = new.price_cents if new is not None else typed_price
        if price is not None:
            raised_to = {"price_cents": dl.raised(price, args.raise_percent)}
            typed[key] = (new or EntryIn()).model_copy(update=raised_to)
            prices += 1
    raised: dict[uuid.UUID, int | None] = {}
    for sheet in (f.sheet for f in _ready(out) if f.sheet):
        rate = rates.get(sheet.id, sheet.rate_cents) or out.rates.hourly_rate_cents
        if rate is not None:
            raised[sheet.id] = dl.raised(rate, args.raise_percent)
    if not prices and not any(r.line.source in ("hours", "hourly") for r in rows):
        raise _no("Aucun prix n'est encore saisi dans ce dossier.")
    return raised


def _proposals(ask: Asker, bid: Bid, work: _Work) -> None:
    """« Reprendre toutes les heures »: the empty lines take their proposal."""
    now = pricing.prices_for_bid(ask.db, bid).surfaces
    without = ", ".join(now.missing_cadences)
    if not now.to_fill:
        if without:
            raise _Stop(f"Combien de m² par heure pour : {without} ?")
        raise _no(surfaces.NOTHING_TO_FILL)
    surfaces.take_all_hours(ask.db, ask.user, bid)
    s = "s" if now.to_fill > 1 else ""
    work.told.append(f"Heures proposées reprises sur {now.to_fill} ligne{s}")
    if without:
        work.more["a_savoir"] = f"Sans cadence, pas d'heures proposées pour : {without}."


# ---------- the file, the quote ------------------------------------------------------------


def _export(ask: Asker, out: PricesOut, args: TenderPrices, work: _Work) -> None:
    file = _file(out, args.file, _ready(out))
    assert file.sheet is not None
    sheet = pricing.get_sheet(ask.db, file.sheet.id)
    made = pricing.export_filled(ask.db, ask.org, ask.user, sheet, ask.means.storage)
    work.told.append(f"« {file_name(file.path)} » est rempli")
    work.screen = f"/fichier/{made.file_id}"


def _quote(ask: Asker, bid: Bid, args: TenderPrices, work: _Work) -> None:
    known = quotes.get_quote(ask.db, bid)
    services = pricing.services_out(ask.db, ask.org.id)
    added = []
    for given in args.quote_lines:
        line, question = priced_line(ask, given, services)
        if line is None:
            raise _Stop(question or NO_FILE)
        added.append(line)
    if added and known is not None:
        raise _no("Ce devis existe déjà : ses lignes se changent avec change_lines.")
    left = credits.org_balance(ask.db, ask.org).total
    # its CCTP is read once: the files alone are free
    quote = quotes.start_quote(
        ask.db, ask.user, bid, known is None, ask.queue, added_lines=added or None
    )
    if quote.status == "error":
        raise _no(quote.error or quotes.FAILED)
    amount = (
        f"{euros(quote.total_ht_cents)} HT, {euros(quote.total_ttc_cents)} TTC"
        if quote.total_ht_cents is not None
        else "prix unitaires, sans total"
    )
    word = "préparé" if known is None else "refait"
    work.told.append(f"Devis {quote.number} {word}, à relire : {amount}")
    if credits.org_balance(ask.db, ask.org).total != left:
        work.more["credits"] = credits_spent(ask, quotes.TASK)
    work.screen = f"/dossiers/{bid.id}?onglet=devis"
    shown = again(ask, "quote", quote.id) if ask.crm else None
    if shown is not None:
        work.cards.append(card(shown, draft=True))


# ---------- the tool -----------------------------------------------------------------------


def _amounts(out: PricesOut, work: _Work) -> dict[str, Any]:
    """The total, the options, what has no price yet: said, and given."""
    totals = {file_name(f.path): f.sheet.total_cents for f in _ready(out) if f.sheet}
    options = max((f.sheet.options_total_cents for f in _ready(out) if f.sheet), default=0)
    amounts = {t for t in totals.values() if t}
    if len(amounts) == 1:
        work.told.append(f"Total de l'offre : {euros(amounts.pop())} HT")
    elif amounts:
        each = ", ".join(f"{name} {euros(t)} HT" for name, t in totals.items() if t)
        work.told.append(f"Totaux : {each}")
    if options:
        work.told.append(f"Options, en plus : {euros(options)} HT")
    rows = _rows(out)
    empty = [r for r in rows if r.line.price_cents is None]
    if empty:
        s = "s" if len(empty) > 1 else ""
        work.told.append(f"Il reste {len(empty)} ligne{s} sans prix : {_names(empty, rows)}")
    uncounted = [r for r in rows if r.line.quantity_from == "missing"]
    if uncounted:
        s = "s" if len(uncounted) > 1 else ""
        names = _names(uncounted, rows)
        work.told.append(f"Il reste {len(uncounted)} ligne{s} sans quantité : {names}")
        work.more["a_demander"] = _how_many(uncounted[0], rows)
    if any(r.line.hours for r in empty) and _shared_rate(out) is None:
        work.more["a_demander"] = RATE
    return said(
        total_ht=euros(max(totals.values(), default=0)) if amounts or totals else None,
        restent_sans_prix=len(empty) or None,
        restent_sans_quantite=len(uncounted) or None,
    )


def _state(out: PricesOut, work: _Work) -> None:
    """Nothing asked but the dossier, or its reading is just over: where the prices are."""
    for f in _ready(out):
        assert f.sheet is not None
        count = len([x for x in f.sheet.lines if not x.excluded])
        s = "s" if count > 1 else ""
        work.told.append(f"« {file_name(f.path)} » est lu : {count} ligne{s}")
    if out.surfaces.to_fill:
        work.more["a_demander"] = (
            f"Pilao propose les heures de {out.surfaces.to_fill} lignes vides : je les reprends ?"
        )


def _types(args: TenderPrices) -> bool:
    return bool(
        args.lines
        or args.rate_euros is not None
        or args.profile_rate
        or args.raise_percent
        or args.set_aside
        or args.take_back
    )


def _do(ask: Asker, bid: Bid, args: TenderPrices, work: _Work) -> None:
    out = pricing.prices_for_bid(ask.db, bid)
    alone = args.step == "quote" and not (_types(args) or args.proposed_hours)
    if not out.files:
        if alone:
            _quote(ask, bid, args, work)
            return
        raise _no(NO_FILE)
    if _read_file(ask, bid, out, args, work) or _read_surfaces(ask, bid, out, args, work):
        return
    before = pricing.typed_of(ask.db, bid)
    if args.undo:
        kept = deeds.before_last(ask, ACTION, bid.id, before)
        if kept is None:
            raise _no(deeds.NOT_UNDONE)
        pricing.put_back(ask.db, ask.user, bid, kept)
        work.told.append("Annulé")
    elif deeds.repeated(ask, TOOL, args) and args.raise_percent:
        work.told.append(deeds.DONE_ALREADY)
        return
    else:
        if _types(args):
            _type(ask, bid, out, args, work)
        if args.proposed_hours:
            _proposals(ask, bid, work)
    after = pricing.typed_of(ask.db, bid)
    deeds.keep(ask, UNDONE if args.undo else ACTION, "bid", bid.id, before, after)
    out = pricing.prices_for_bid(ask.db, bid)
    if not work.told:
        _state(out, work)
    work.more |= _amounts(out, work)
    if args.step == "file":
        _export(ask, out, args, work)
    if args.step == "quote":
        _quote(ask, bid, args, work)


def price_tender(ask: Asker, args: TenderPrices) -> ToolOut:
    work, bid, problem = _Work(), None, {}
    try:
        _profile(ask, args, work)
        if args.what is None:
            if not work.told or args.lines or args.step or args.proposed_hours:
                raise _Stop(WHICH)
        else:
            found = dossier_of(ask, args.what)
            if isinstance(found, ToolOut):
                return found
            bid = found
            work.screen = f"/dossiers/{bid.id}?onglet=prix"
            work.cards = cards_of(ask, bid)
            _do(ask, bid, args, work)
    except _Stop as exc:
        problem = {exc.key: str(exc)}
    except _Waits as exc:
        problem = dict(exc.out.facts)
    except ApiError as exc:  # what was done before stays, and is told
        ask.db.rollback()
        problem = {"probleme": exc.message}
    fait = " ".join(t if t[-1] in ".!?…" else f"{t}." for t in work.told)
    return ToolOut(
        ok=not problem,
        facts=said(fait=fait or None) | work.more | problem,
        open=work.screen if not problem or work.told else None,
        cards=work.cards,
        follows=work.follows,
    )
