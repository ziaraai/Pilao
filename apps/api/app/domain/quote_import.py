"""A quote made before Pilao (an Excel, a PDF, a photo), read to enter the register.

The model says what it read; the server keeps what the file really says and checks the sums:
quantity × price, the lines against the total, the VAT. What is missing stays empty, what
nothing confirms is told (``notes``, shown in yellow next to its field). The company confirms.
"""

import re
import unicodedata
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import date
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

from app.domain.company_names import looks_public
from app.domain.crm import normalize_name

DEFAULT_VALIDITY = 30
DEFAULT_VAT = 2000
MAX_LINES = 50
VAT_RATES = (2000, 1000, 850, 550, 210, 0)
CLIENT_FIELDS = (
    "name",
    "siret",
    "address_line",
    "postal_code",
    "city",
    "email",
    "phone",
    "contact_name",
)

NOT_A_QUOTE = "Ce document n'a pas l'air d'être un devis : vérifiez tout avant d'enregistrer."
OTHER_COMPANY = "Ce devis est au nom de « {} », pas au vôtre : vérifiez que c'est le bon fichier."
TOO_MANY = "Ce devis a plus de {} lignes : seules les premières sont reprises."
NOT_READ = "Pas lu dans le fichier : à compléter."
CHECK_PHOTO = "Lu sur une photo : à vérifier."
NOT_IN_FILE = "Chiffre pas retrouvé dans le fichier : à vérifier."
OURSELVES = "Le seul nom lu est le vôtre : indiquez le client."


class ReadClient(BaseModel):
    name: str | None = None
    siret: str | None = None
    address_line: str | None = None
    postal_code: str | None = None
    city: str | None = None
    email: str | None = None
    phone: str | None = None
    contact_name: str | None = None

    @field_validator("*", mode="before")
    @classmethod
    def _text(cls, value: Any) -> Any:
        return _as_text(value)


class ReadLine(BaseModel):
    label: str = Field(max_length=2000)
    unit: str | None = None
    quantity: str | None = None
    unit_price: str | None = None
    total: str | None = None
    vat: str | None = None
    option: bool = False

    @field_validator("unit", "quantity", "unit_price", "total", "vat", mode="before")
    @classmethod
    def _text(cls, value: Any) -> Any:
        return _as_text(value)


class QuoteReadOut(BaseModel):
    """The answer of the prompt ``lecture_devis``: everything as it is written."""

    is_quote: bool = True
    issuer_name: str | None = None
    client: ReadClient = Field(default_factory=ReadClient)
    site_address: str | None = None
    title: str | None = None
    number: str | None = None
    issued_on: str | None = None
    validity_days: int | None = None
    valid_until: str | None = None
    lines: list[ReadLine] = Field(default_factory=list, max_length=400)
    discount: str | None = None
    vat_rates: list[str] = Field(default_factory=list, max_length=20)
    total_ht: str | None = None
    total_vat: str | None = None
    total_ttc: str | None = None

    @field_validator(
        "issuer_name",
        "site_address",
        "title",
        "number",
        "issued_on",
        "valid_until",
        "discount",
        "total_ht",
        "total_vat",
        "total_ttc",
        mode="before",
    )
    @classmethod
    def _text(cls, value: Any) -> Any:
        return _as_text(value)

    @field_validator("vat_rates", mode="before")
    @classmethod
    def _rates(cls, value: Any) -> Any:
        if value is None:
            return []
        return [str(v) for v in value if v is not None] if isinstance(value, list) else [str(value)]

    @field_validator("client", mode="before")
    @classmethod
    def _client(cls, value: Any) -> Any:
        return value or {}


def _as_text(value: Any) -> Any:
    """A model may answer 120 for « 120 », or an empty text for nothing."""
    if isinstance(value, int | float) and not isinstance(value, bool):
        return format(Decimal(str(value)), "f")
    if isinstance(value, str):
        return " ".join(value.split()) or None
    return value


@dataclass(frozen=True)
class Company:
    name: str
    siren: str


@dataclass(frozen=True)
class Known:
    """A client already in the CRM."""

    id: Any
    name: str
    siret: str | None
    email: str | None


@dataclass(frozen=True)
class Note:
    """Something to check: ``on`` names the field (« number », « lines.2 », « total »…).
    ``serious``: an amount that does not hold. Only someone who has the file before their eyes
    can say what is right: never saved from a conversation (ADR-081)."""

    on: str
    text: str
    serious: bool = False


@dataclass(frozen=True)
class Line:
    label: str
    unit: str
    quantity: str
    price_cents: int
    option: bool = False


@dataclass
class Found:
    client: dict[str, str] = field(default_factory=dict)
    site_address: str | None = None
    title: str | None = None
    number: str | None = None
    issued_on: date | None = None
    validity_days: int = DEFAULT_VALIDITY
    lines: list[Line] = field(default_factory=list)
    vat_bp: int = DEFAULT_VAT
    total_ht_cents: int = 0  # of the lines kept
    written_ht_cents: int | None = None
    written_ttc_cents: int | None = None
    notes: list[Note] = field(default_factory=list)

    def tell(self, on: str, text: str, serious: bool = False) -> None:
        self.notes.append(Note(on, text, serious))


# ---------- figures as people write them ---------------------------------------------------

_FREE = re.compile(
    r"^(inclus|incluse|compris|comprise|offert|offerte|gratuit|gratuite)s?$", re.IGNORECASE
)
_NUMBER = re.compile(r"\d+(?:[.,]\d+)*")


def number_of(text: str | None) -> Decimal | None:
    """« 1 234,56 € », « 1.234,56 », « 1,234.56 », « 1234.5 »; None: no single number there."""
    if not text:
        return None
    plain = re.sub(r"(?<=\d)[\s\u00a0\u202f'](?=\d{3}(?!\d))", "", text)
    found = _NUMBER.findall(plain)
    if len(found) != 1:
        return None
    digits = found[0]
    last = max(digits.rfind(","), digits.rfind("."))
    if last >= 0 and (digits.count(digits[last]) == 1):
        digits = re.sub(r"[.,]", "", digits[:last]) + "." + digits[last + 1 :]
    else:
        digits = re.sub(r"[.,]", "", digits)
    try:
        value = Decimal(digits)
    except InvalidOperation:
        return None
    before = plain[: plain.index(found[0])]
    return -value if re.search(r"[-−–]\s*$", before) else value


def cents_of(text: str | None) -> int | None:
    value = number_of(text)
    return None if value is None else _round(value * 100)


def _round(value: Decimal) -> int:
    return int(value.quantize(Decimal(1), ROUND_HALF_UP))


def euros(cents: int) -> str:
    text = f"{abs(cents) / 100:,.2f}".replace(",", " ").replace(".", ",")
    return f"{'-' if cents < 0 else ''}{text} €"


def _rate(text: str | None) -> int | None:
    """« 20 % » → 2000, only a rate that exists in France."""
    value = number_of(text)
    if value is None:
        return None
    bp = _round(value * 100) if value >= 1 or value == 0 else _round(value * 10_000)
    return bp if bp in VAT_RATES else None


def _rate_text(bp: int) -> str:
    return f"{bp / 100:g} %".replace(".", ",")


_UNITS = {
    "m²": ("m2", "m²", "metre carre", "metres carres"),
    "ml": ("ml", "m", "metre lineaire", "metres lineaires", "metre", "metres"),
    "m³": ("m3", "m³", "metre cube", "metres cubes"),
    "heure": ("h", "hr", "hrs", "heure", "heures"),
    "jour": ("j", "jr", "jrs", "jour", "jours", "journee", "journees"),
    "forfait": ("forfait", "forfaits", "ft", "fft", "f", "ff", "ens", "ensemble"),
    "u": ("u", "un", "unite", "unites", "pce", "pces", "piece", "pieces", "pc", "nb"),
    "passage": ("passage", "passages"),
    "mois": ("mois", "mensuel"),
}


def unit_of(text: str) -> str | None:
    """The unit of Pilao for the one written, or None when it has none like it."""
    plain = _fold(text).replace("²", "2").replace("³", "3").strip(" .")
    for unit, spellings in _UNITS.items():
        if plain in spellings:
            return unit
    return None


# ---------- what the file says -------------------------------------------------------------


def _fold(text: str) -> str:
    marked = text.replace("²", "2").replace("³", "3")
    plain = unicodedata.normalize("NFKD", marked)
    return "".join(ch for ch in plain if not unicodedata.combining(ch)).casefold()


def _words(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]{2,}", _fold(text)))


class Written:
    """The text of the file, asked whether it has something. None: a photo, nothing to ask."""

    def __init__(self, text: str | None) -> None:
        self.text = text
        if text is None:
            return
        self._words = _words(text)
        self._tight = re.sub(r"\s", "", _fold(text))
        self._digits = re.sub(r"\D", "", text)
        spaced = re.sub(r"(?<=\d)[ \u00a0\u202f'](?=\d{3}(?!\d))", "", text)
        self._numbers = {
            abs(n)
            for source in (text, spaced)
            for token in re.findall(r"\d+(?:[.,]\d+)*", source)
            if (n := number_of(token)) is not None
        }

    def words(self, value: str) -> bool:
        wanted = _words(value)
        if self.text is None or not wanted:
            return bool(wanted)
        return len(wanted & self._words) >= max(1, round(0.7 * len(wanted)))

    def exact(self, value: str) -> bool:
        return self.text is None or re.sub(r"\s", "", _fold(value)) in self._tight

    def digits(self, value: str) -> bool:
        return self.text is None or re.sub(r"\D", "", value) in self._digits

    def number(self, value: Decimal) -> bool:
        return self.text is None or abs(value) in self._numbers

    def day(self, value: date) -> bool:
        """« 12/03/2025 », « 12.3.25 », « 2025-03-12 », « 12 mars 2025 »."""
        if self.text is None:
            return True
        months = [
            "janvier",
            "fevrier",
            "mars",
            "avril",
            "mai",
            "juin",
            "juillet",
            "aout",
            "septembre",
            "octobre",
        ]
        month = [*months, "novembre", "decembre"][value.month - 1]
        d, m, y = value.day, value.month, value.year
        year = f"(?:{y}|{y % 100:02d})"
        forms = (
            rf"(?<!\d)0?{d}\s*[/.\- ]\s*0?{m}\s*[/.\- ]\s*{year}(?!\d)",
            rf"(?<!\d){y}\s*[/.\-]\s*0?{m}\s*[/.\-]\s*0?{d}(?!\d)",
            rf"(?<!\d)0?{d}(?:er)?\s+{month[:3]}[a-z]*\.?\s+{year}(?!\d)",
        )
        folded = _fold(self.text)
        return any(re.search(form, folded) for form in forms)


# ---------- the checks ---------------------------------------------------------------------


def check(read: QuoteReadOut, text: str | None, company: Company, today: date) -> Found:
    """What is kept of a quote read, and what to check. ``text`` is None for a photo: nothing to
    compare with, so what no sum confirms is told."""
    found, written = Found(), Written(text)
    if not read.is_quote:
        found.tell("file", NOT_A_QUOTE, serious=True)
    issuer = normalize_name(read.issuer_name or "")
    if issuer and not _same_name(issuer, normalize_name(company.name)):
        found.tell("file", OTHER_COMPANY.format(read.issuer_name))
    _client(found, read, written, company)
    if read.title and written.words(read.title):
        found.title = read.title[:300]
    if read.site_address and written.words(read.site_address):
        found.site_address = read.site_address[:300]
    _header(found, read, written, today)
    _lines(found, read, written)
    _vat(found, read)
    _total(found, read)
    return found


def _same_name(one: str, other: str) -> bool:
    """« ENG PRO » and « ENG PRO SAS », « EngPro »."""
    a, b = one.replace(" ", ""), other.replace(" ", "")
    return bool(a and b) and (a.startswith(b) or b.startswith(a))


def _client(found: Found, read: QuoteReadOut, written: Written, company: Company) -> None:
    client = read.client
    siret = re.sub(r"\D", "", client.siret or "")
    ourselves = siret.startswith(company.siren) if siret and company.siren else False
    if client.name and _same_name(normalize_name(client.name), normalize_name(company.name)):
        ourselves = True
    if ourselves:
        found.tell("client.name", OURSELVES)
        return
    kept: dict[str, str] = {}
    if client.name and written.words(client.name):
        kept["name"] = client.name[:200]
    if len(siret) == 14 and written.digits(siret):
        kept["siret"] = siret
    if client.email and "@" in client.email and written.exact(client.email):
        kept["email"] = client.email.strip().lower()
    if client.phone and len(re.sub(r"\D", "", client.phone)) >= 9 and written.digits(client.phone):
        kept["phone"] = client.phone[:40]
    code = client.postal_code or ""
    if re.fullmatch(r"\d{5}", code) and written.digits(code):
        kept["postal_code"] = code
    for name in ("address_line", "city", "contact_name"):
        value = getattr(client, name)
        if value and written.words(value):
            kept[name] = value[:200]
    if "name" not in kept:  # an address without a name says nothing: the company types both
        found.tell("client.name", NOT_READ)
        kept = {k: v for k, v in kept.items() if k == "siret"}
    elif written.text is None:
        found.tell("client.name", CHECK_PHOTO)
    found.client = kept


def _day(text: str | None) -> date | None:
    try:
        return date.fromisoformat((text or "").strip()[:10])
    except ValueError:
        return None


def _header(found: Found, read: QuoteReadOut, written: Written, today: date) -> None:
    if read.number and len(read.number) <= 40 and written.exact(read.number):
        found.number = read.number
    if found.number is None:
        found.tell("number", "Numéro pas lu : sans numéro, Pilao donne le sien.")
    elif written.text is None:
        found.tell("number", CHECK_PHOTO)
    day = _day(read.issued_on)
    if day and date(2000, 1, 1) <= day <= today and written.day(day):
        found.issued_on = day
    if found.issued_on is None:
        found.tell("issued_on", "Date pas lue : à compléter.")
    elif written.text is None:
        found.tell("issued_on", CHECK_PHOTO)
    until = _day(read.valid_until)
    days = read.validity_days
    if days is None and until and found.issued_on:
        days = (until - found.issued_on).days
    if days is not None and 1 <= days <= 365:
        found.validity_days = days


def _lines(found: Found, read: QuoteReadOut, written: Written) -> None:
    for item in read.lines:
        quantity, price = number_of(item.quantity), cents_of(item.unit_price)
        total = cents_of(item.total)
        free = any(t and _FREE.match(t.strip(" .")) for t in (item.unit_price, item.total))
        if quantity is None and price is None and total is None and not free:
            continue  # a title, a comment
        if len(found.lines) == MAX_LINES:
            found.tell("file", TOO_MANY.format(MAX_LINES), serious=True)
            break
        _line(found, item, written, quantity, price, total, free)
    discount = cents_of(read.discount)
    if discount:
        off = -abs(discount)
        if not any(line.price_cents == off for line in found.lines):
            found.lines.append(Line("Remise", "forfait", "1", off))


def _line(
    found: Found,
    item: ReadLine,
    written: Written,
    quantity: Decimal | None,
    price: int | None,
    total: int | None,
    free: bool,
) -> None:
    place = f"lines.{len(found.lines)}"
    label = " ".join(item.label.split())[:300] or "Prestation"
    unit = unit_of(item.unit) if item.unit else None
    told: list[str] = []
    wrong: list[str] = []
    if item.unit and unit is None:
        told.append(f"Unité « {item.unit[:40]} » inconnue de Pilao : « u » à la place.")
        unit = "u"
    if quantity is None or quantity <= 0:
        quantity = Decimal(1)
    unit = unit or ("forfait" if quantity == 1 else "u")
    figures = [number_of(t) for t in (item.quantity, item.unit_price, item.total)]
    confirmed = False
    if price is None and free:
        price, confirmed = 0, True
    elif price is None and total is not None:
        exact = Decimal(total) / quantity
        if exact == exact.to_integral_value():
            price, confirmed = int(exact), quantity != 1 or written.text is not None
        else:  # 130 € for 7 hours: no unit price gives it, the amount stays true
            told.append("Prix unitaire pas lu : la ligne est reprise au forfait.")
            label = f"{label[:270]} ({format(quantity.normalize(), 'f')} {unit})"
            unit, quantity, price = "forfait", Decimal(1), total
    elif price is None:
        wrong.append("Prix pas lu : à compléter.")
        price = 0
    elif total is not None:
        made = _round(quantity * price)
        # a unit price rounded to the cent moves the sum by half a cent per unit
        if abs(made - total) <= 1 + _round(quantity / 2):
            confirmed = True
        else:
            wrong.append(f"Quantité × prix = {euros(made)}, le fichier écrit {euros(total)}.")
    # a quantity of 1 is often left out: the model may say it
    if any(f is not None and f != 1 and not written.number(f) for f in figures):
        wrong.append(NOT_IN_FILE)
    elif not told and not wrong and not confirmed and written.text is None:
        told.append(CHECK_PHOTO)
    found.lines.append(
        Line(label, unit, format(quantity.normalize(), "f"), price or 0, item.option)
    )
    if told or wrong:
        found.tell(place, " ".join([*told, *wrong]), serious=bool(wrong))


def _vat(found: Found, read: QuoteReadOut) -> None:
    rates = {bp for text in read.vat_rates if (bp := _rate(text)) is not None}
    weight: dict[int, Decimal] = {}
    for item in read.lines:
        bp = _rate(item.vat)
        if bp is not None:
            rates.add(bp)
            amount = number_of(item.total)
            if amount is None:
                amount = (number_of(item.quantity) or Decimal(1)) * (
                    number_of(item.unit_price) or Decimal(0)
                )
            weight[bp] = weight.get(bp, Decimal(0)) + amount
    ht, vat, ttc = cents_of(read.total_ht), cents_of(read.total_vat), cents_of(read.total_ttc)
    if vat is None and ht is not None and ttc is not None:
        vat = ttc - ht
    if len(rates) == 1:
        found.vat_bp = rates.pop()
        return
    if rates:
        found.vat_bp = max(rates, key=lambda bp: (weight.get(bp, Decimal(0)), bp))
        others = " et ".join(_rate_text(bp) for bp in sorted(rates))
        found.tell(
            "vat",
            f"Ce devis a plusieurs taux de TVA ({others}) : Pilao en garde un par devis. "
            "Le montant HT est juste ; pour le TTC, le fichier d'origine fait foi.",
        )
        return
    if ht and vat is not None:
        for bp in VAT_RATES:
            if abs(vat - _round(Decimal(ht) * bp / 10_000)) <= 2:
                found.vat_bp = bp
                return
    found.tell("vat", f"Taux de TVA pas lu : {_rate_text(DEFAULT_VAT)} par défaut.")


def _total(found: Found, read: QuoteReadOut) -> None:
    made = sum(
        _round(Decimal(line.quantity) * line.price_cents) for line in found.lines if not line.option
    )
    found.total_ht_cents = made
    ht, ttc = cents_of(read.total_ht), cents_of(read.total_ttc)
    found.written_ht_cents, found.written_ttc_cents = ht, ttc
    if not found.lines:
        found.tell("total", "Aucune ligne lue : ajoutez-les, ou un prix global.", serious=True)
    elif ht is not None:
        if abs(made - ht) <= 1 + len(found.lines):
            return
        if ttc is not None and ttc != ht and abs(made - ttc) <= 1 + len(found.lines):
            found.tell("total", "Les prix des lignes sont TTC : passez-les en HT.", serious=True)
            return
        gap = f"Les lignes font {euros(made)} HT, le fichier écrit {euros(ht)} HT."
        found.tell("total", gap, serious=True)
    elif ttc is not None:
        with_tax = made + _round(Decimal(made) * found.vat_bp / 10_000)
        if abs(with_tax - ttc) > 1 + len(found.lines):
            gap = f"Les lignes font {euros(with_tax)} TTC, le fichier écrit {euros(ttc)}."
            found.tell("total", gap, serious=True)


# ---------- the client -------------------------------------------------------------------------

_PERSON = re.compile(r"^(m\.|(mr|mme|mlle|monsieur|madame)\b)", re.IGNORECASE)


def kind_of(name: str, siret: str | None) -> Literal["company", "public", "individual"]:
    """The kind of a client from what the quote says of it: changed on its record if wrong."""
    if looks_public(name):
        return "public"
    return "individual" if siret is None and _PERSON.match(name.strip()) else "company"


def same_client(client: Mapping[str, str], known: Iterable[Known]) -> list[Any]:
    """The clients this one may be: same SIRET, else same name, else same e-mail."""
    rows = list(known)
    siret, email = client.get("siret"), (client.get("email") or "").casefold()
    name = normalize_name(client.get("name") or "")
    for same in (
        [k.id for k in rows if siret and k.siret == siret],
        [k.id for k in rows if name and normalize_name(k.name) == name],
        [k.id for k in rows if email and (k.email or "").casefold() == email],
    ):
        if same:
            return same
    return []
