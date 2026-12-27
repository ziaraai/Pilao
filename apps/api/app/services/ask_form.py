"""« Faire remplir par quelqu'un » (US-4.14, ADR-101): a Word with yellow boxes that asks only
what is missing, in a dossier or in the profile; given back, it is read, shown, then saved.

Rules only, no AI: a question is recognized by its words, a list by its headers. What is not
recognized is shown, never dropped in silence. Nothing is saved before the company says so, and
each answer is saved by the same ways as the screens."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from typing import Any

from fastapi.exceptions import RequestValidationError
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.errors import ApiError
from app.db.models import Bid, Organization, User
from app.documents.ask_form import read as read_word
from app.domain.ask_form import Ask, AskForm, AskTable, FilledForm, FilledTable
from app.domain.company_sources import MACHINE_FIELDS, PRODUCT_FIELDS
from app.domain.essentials import USUAL_COMMITMENTS
from app.domain.form_lines import hint, profile_change
from app.domain.memoir_checks import marker_key
from app.domain.to_fill import THEMES, Theme, noisy
from app.domain.vault import paris_today
from app.exports.ask_form_docx import build
from app.exports.dc_forms import is_turnover
from app.schemas.ask_form import (
    WordAnswerOut,
    WordChangeOut,
    WordErrorOut,
    WordFailedOut,
    WordLineOut,
    WordReadOut,
    WordSavedOut,
    WordSaveIn,
    WordUnknownOut,
)
from app.schemas.to_fill import ToFillRowOut
from app.services import means_import as means
from app.services import profile_lines
from app.services.bid_answers import COMMITMENT, LINE, PROMISE
from app.services.company_facts import commit_to, commitments
from app.services.document_answers import file_in_profile, unfiled
from app.services.documents import load_logo
from app.services.profile import get_or_create_profile
from app.services.profile_lines import LineKind
from app.services.reference_import import AMOUNT, REFERENCES
from app.services.sheet_import import Sheet, friendly, norm, read_row
from app.services.to_fill import Board, identity_of, line_label
from app.services.to_fill_answers import Desk
from app.services.vault import usable_documents
from app.storage.objects import ObjectStorage

PROFILE = "pilao:profil"
TITLE = "À remplir"
THEME_NAMES: dict[Theme, str] = {
    "team": "L'équipe",
    "trainings": "Les formations",
    "references": "Les références",
    "means": "Le matériel et les produits",
    "commitments": "Les engagements",
    "company": "L'entreprise",
    "market": "L'organisation du marché",
}
_PROMISED = "Ce que l'entreprise accepte de tenir sur ses marchés."
NEED_PRICES = "Seul un compte qui voit les prix peut enregistrer un montant."


# ---------- the lists -----------------------------------------------------------------------------


@dataclass(frozen=True)
class ListDef:
    sheet: Sheet[Any]
    columns: tuple[str, ...]
    title: str  # as a mistake names it: « Machines, ligne 2 »
    intro: str
    wide: bool = False


TABLES: dict[LineKind, ListDef] = {
    "staff": ListDef(
        means.STAFF,
        ("qualification", "count", "status"),
        "Personnel",
        "Une ligne par métier. Exemple : Agent de propreté, 12, 10 CDI et 2 CDD.",
    ),
    "equipment": ListDef(
        means.EQUIPMENT,
        ("name", "quantity", "brand", "model", "noise_db"),
        "Machines",
        "Une ligne par machine. La marque, le modèle et le bruit (en dB) sont sur la plaque ou "
        "dans la notice. Exemple : Autolaveuse, 2, Nilfisk, SC351, 66.",
    ),
    "product": ListDef(
        means.PRODUCTS,
        ("name", "brand", "model", "usage", "standard"),
        "Produits",
        "Une ligne par produit. Exemple : Sani Plus, Hydrachim, 420103, sanitaires, EN 14476. "
        "Joignez aussi la fiche de sécurité de chaque produit.",
    ),
    "person": ListDef(
        means.PEOPLE,
        (
            "role",
            "name",
            "job_title",
            "years_total",
            "years_company",
            "diplomas",
            "worksites",
            "agreed",
        ),
        "Encadrement",
        "Les personnes qui dirigent les chantiers. Ni adresse, ni date de naissance, ni téléphone. "
        "Sans « oui » dans la dernière colonne, la personne ne sera pas nommée dans les offres.",
        wide=True,
    ),
    "reference": ListDef(
        REFERENCES,
        (
            "client_name",
            "client_type",
            "title",
            "location",
            "year",
            "surface_m2",
            "amount",
            "contact",
            "citation",
        ),
        "Références",
        "Trois chantiers semblables suffisent. Contact : la personne que l'acheteur peut appeler ; "
        "« oui » si elle est d'accord.",
        wide=True,
    ),
}
OF_FORM: dict[str, LineKind] = {
    "staff": "staff",
    "equipment": "equipment",
    "product": "product",
    "reference": "reference",
}
_LEADERS = {"site_manager": "Responsable de chantier", "deputy": "Suppléant"}
_WORDS = {
    **_LEADERS,
    "team_leader": "Chef d'équipe",
    "other": "Autre",
    "yes": "oui",
    "no": "non",
    "public": "public",
    "private": "privé",
    "owned": "en propriété",
    "rented": "en location",
}
_HIDDEN = {"reference": frozenset({"amount_cents"})}


def header_of(table: ListDef, field: str) -> str:
    return next(label for name, label, _ in table.sheet.columns if name == field)


def _written(field: str, value: Any) -> str:
    """A value as the Word shows it, and reads it back."""
    if value is None or value == [] or value is False and field == "agreed":
        return ""
    if value is True:
        return "oui"
    if isinstance(value, date):
        return f"{value:%d/%m/%Y}"
    if field in ("amount", "amount_cents"):
        return str(value // 100)
    return _WORDS.get(str(value), str(value))


def _cells(table: ListDef, columns: Sequence[str], line: Any) -> tuple[str, ...]:
    held = {"amount": "amount_cents"}
    return tuple(_written(c, getattr(line, held.get(c, c))) for c in columns)


def _holes(kind: LineKind, line: Any) -> bool:
    """Something almost every buyer asks is missing in this line."""
    match kind:
        case "equipment":
            loud = line.noise_db is None and noisy(f"{line.name} {line.category or ''}")
            return loud or not (line.brand or line.model)
        case "product":
            return not ((line.brand or line.model) and line.usage)
        case "person":
            return line.role in _LEADERS and not (line.job_title and line.years_total)
        case "reference":
            return line.contact is None
    return False


def _table(db: Session, kind: LineKind, sees_prices: bool) -> AskTable | None:
    """The list with its holes, and blank lines; None when nothing is missing."""
    table, held = TABLES[kind], profile_lines.lines_of(db, kind)
    shown = [line for line in held if _holes(kind, line)]
    blanks = {"staff": 5, "equipment": 4, "product": 4, "person": 2, "reference": 0}[kind]
    columns = [c for c in table.columns if sees_prices or c != "amount"]
    rows = [_cells(table, columns, line) for line in shown]
    if kind == "person":
        absent = [role for role in _LEADERS if all(p.role != role for p in held)]
        rows += [(_LEADERS[role], *[""] * (len(columns) - 1)) for role in absent]
        if not rows:
            return None
    elif kind == "reference":
        shown, rows = shown[:3], rows[:3]
        blanks = 3 - min(len(held), 3)
        if not blanks and len(held) - sum(_holes(kind, line) for line in held) >= 3:
            return None
    elif held and not shown:
        return None
    return AskTable(
        table.title,
        table.intro,
        tuple(header_of(table, c) for c in columns),
        tuple(rows),
        tuple(line.id.hex for line in shown),
        blanks,
        table.wide,
    )


# ---------- the Word --------------------------------------------------------------------------------


def _by_theme(asks: Sequence[tuple[Theme, Ask]]) -> tuple[tuple[str, tuple[Ask, ...]], ...]:
    return tuple(
        (THEME_NAMES[theme], found)
        for theme in THEMES
        if (found := tuple(ask for t, ask in asks if t == theme))
    )


def _asked(row: ToFillRowOut) -> bool:
    return row.form == "words" and not row.key.startswith(PROMISE)


def form_of_bid(db: Session, bid: Bid, user: User) -> AskForm:
    board = Board(db, bid, user.can_see_prices)
    todo = [row for row in board.rows if row.state == "todo"]
    kinds = [OF_FORM[r.form] for r in todo if r.form in OF_FORM]
    asks = [
        (r.theme, Ask(r.key, r.label, r.help, r.example))
        for r in todo
        if _asked(r) and not (r.key.startswith("contact:") and "reference" in kinds)
    ]  # a contact is a column of the table of the references
    return AskForm(
        about=f"pilao:{bid.id}",
        title=TITLE,
        subtitle=bid.title,
        company=board.org.name,
        questions=_by_theme(asks),
        tables=tuple(t for k in kinds if (t := _table(db, k, user.can_see_prices))),
        papers=tuple(f"Attestation : {r.label}" for r in todo if r.form == "vault"),
    )


def word_of_bid(db: Session, bid: Bid, user: User, storage: ObjectStorage) -> bytes:
    org = db.get_one(Organization, bid.org_id)
    form = form_of_bid(db, bid, user)
    return build(form, brand_color=org.brand_color, logo=load_logo(db, org, storage))


def _profile_asks(db: Session, org: Organization, sees_prices: bool) -> dict[str, tuple[Theme, Ask, str | None]]:  # fmt: skip
    """The questions of the profile, with what it says today."""
    found: dict[str, tuple[Theme, Ask, str | None]] = {}
    for promise in commitments(db):
        key = COMMITMENT + promise.key
        ask = Ask(key, promise.label, _PROMISED, USUAL_COMMITMENTS[promise.key].example)
        found[key] = "commitments", ask, promise.value
    for text, value in identity_of(org, get_or_create_profile(db, org)).items():
        line = marker_key(text)
        if is_turnover(line) and not sees_prices:
            continue
        known = hint(line)
        example = known.example.removeprefix("ex. ") if known and known.example else None
        ask = Ask(LINE + line, line_label(text), known.help if known else None, example)
        found[LINE + line] = "company", ask, value
    return found


def word_of_profile(db: Session, org: Organization, user: User, storage: ObjectStorage) -> bytes:
    asks = _profile_asks(db, org, user.can_see_prices).values()
    insured = any(d.kind == "insurance_rc_pro" for d in usable_documents(db, org, paris_today()))
    form = AskForm(
        about=PROFILE,
        title=TITLE,
        subtitle="Les informations de l'entreprise pour ses appels d'offres",
        company=org.name,
        questions=_by_theme([(theme, ask) for theme, ask, value in asks if not value]),
        tables=tuple(t for k in TABLES if (t := _table(db, k, user.can_see_prices))),
        papers=() if insured else ("Attestation d'assurance responsabilité civile, en cours",),
    )
    word = build(form, brand_color=org.brand_color, logo=load_logo(db, org, storage))
    db.commit()  # the profile, made on its first reading
    return word


# ---------- the way back ------------------------------------------------------------------------------


@dataclass(frozen=True)
class _Known:
    """A question as it stands today."""

    key: str
    label: str
    current: str | None
    keep_in: str | None = None


def _same_words(one: str | None, other: str | None) -> bool:
    return norm(one or "") == norm(other or "")


def _read(
    db: Session, form: FilledForm, known: Sequence[_Known], about: str, user: User
) -> WordReadOut:
    out = WordReadOut(
        other=form.about is not None and form.about != about,
        answers=[],
        lines=[],
        errors=[],
        unknown=[],
    )
    by_label: dict[str, list[_Known]] = {}
    for question in known:
        by_label.setdefault(marker_key(question.label), []).append(question)
    for label, answer in form.answers:
        asked = by_label.get(marker_key(label), [])
        if not asked and not user.can_see_prices and is_turnover(marker_key(label)):
            out.errors.append(WordErrorOut(where=label, error=NEED_PRICES))
        elif not asked:
            out.unknown.append(WordUnknownOut(label=label, answer=answer))
        out.answers += [
            WordAnswerOut(
                key=q.key, label=q.label, answer=answer, current=q.current, keep_in=q.keep_in
            )
            for q in asked
            if not _same_words(q.current, answer)
        ]
    for table in form.tables:
        _read_table(db, table, out, user)
    return out


def _kind_of(headers: Sequence[str]) -> LineKind | None:
    """The list these headers belong to: every column it needs is there."""
    for kind, table in TABLES.items():
        keys = table.sheet.header_keys()
        found = {keys.get(norm(h)) for h in headers}
        if all(name in found for name, _, required in table.sheet.columns if required):
            return kind
    return None


def _read_table(db: Session, filled: FilledTable, out: WordReadOut, user: User) -> None:
    kind = _kind_of(filled.headers)
    if kind is None:
        out.unknown += [
            WordUnknownOut(label=filled.headers[0] if filled.headers else "", answer=" · ".join(r))
            for r in ([cell for cell in row if cell] for row in filled.rows)
            if r
        ]
        return
    table = TABLES[kind]
    keys = table.sheet.header_keys()
    columns = [keys.get(norm(h)) for h in filled.headers]
    held = {line.id.hex: line for line in profile_lines.lines_of(db, kind)}
    rows = zip(filled.rows, filled.ids, strict=True)
    for number, (cells, made_from) in enumerate(rows, start=1):
        values = {c: v for c, v in zip(columns, cells, strict=False) if c and v}
        if not set(values) - {"role"}:  # a line left blank, or only its role written by Pilao
            continue
        row = read_row(number, values, table.sheet)
        if row.data is None:
            where = f"{table.title}, ligne {number}"
            out.errors.append(WordErrorOut(where=where, error=row.error or ""))
        elif line := _line(kind, row.data, held, made_from, user):
            out.lines.append(line)


def _line(
    kind: LineKind, data: BaseModel, held: dict[str, Any], made_from: str | None, user: User
) -> WordLineOut | None:
    """A new line, or what changes in the one it is about; None when it says nothing new."""
    unseen = frozenset() if user.can_see_prices else _HIDDEN.get(kind, frozenset())
    said = {
        k: v
        for k, v in data.model_dump(exclude_unset=True).items()
        if v not in (None, "", []) and k not in unseen
    }
    line = held.get(made_from or "") or profile_lines.same(kind, said, list(held.values()))
    stock = line is not None and profile_lines.in_stock(line)
    if stock:  # the quantity is the stock's to count
        said = {k: v for k, v in said.items() if k in {*MACHINE_FIELDS, *PRODUCT_FIELDS}}
    columns = TABLES[kind].sheet.columns
    labels = {"amount_cents": AMOUNT} | {name: label for name, label, _ in columns}
    changes = []
    for field, value in said.items():
        before = getattr(line, field) if line is not None else None
        if line is not None and _same_words(_written(field, before), _written(field, value)):
            said[field] = before
            continue
        changes.append(
            WordChangeOut(
                label=labels.get(field, field),
                before=_written(field, before) or None,
                after=_written(field, value),
            )
        )
    if not changes:
        return None
    name = profile_lines.name_of(kind, line if line is not None else data)
    return WordLineOut(
        kind=kind,
        name=name,
        into=line.id if line is not None else None,
        in_stock=stock,
        line=type(data).model_construct(**said).model_dump(mode="json", exclude_unset=True),
        changes=changes,
    )


def read_for_bid(db: Session, bid: Bid, user: User, content: bytes) -> WordReadOut:
    rows = Board(db, bid, user.can_see_prices).rows
    known = [_Known(r.key, r.label, r.value, r.keep_in) for r in rows if _asked(r)]
    return _read(db, read_word(content), known, f"pilao:{bid.id}", user)


def read_for_profile(db: Session, org: Organization, user: User, content: bytes) -> WordReadOut:
    known = [
        _Known(key, ask.label, value)
        for key, (_, ask, value) in _profile_asks(db, org, user.can_see_prices).items()
    ]
    return _read(db, read_word(content), known, PROFILE, user)


# ---------- saving --------------------------------------------------------------------------------------


def _message(exc: ApiError | RequestValidationError, kind: LineKind) -> str:
    return exc.message if isinstance(exc, ApiError) else friendly(exc, TABLES[kind].sheet)


class _Saving:
    def __init__(
        self, db: Session, org: Organization, user: User, data: WordSaveIn, storage: ObjectStorage
    ) -> None:
        self.db, self.org, self.user, self.data, self.storage = db, org, user, data, storage
        self.out = WordSavedOut(answers=0, lines=0, failed=[])

    def fail(self, label: str, error: str) -> None:
        self.db.rollback()
        self.out.failed.append(WordFailedOut(label=label, error=error))

    def lines(self) -> None:
        """One mistake does not lose the others."""
        for given in self.data.lines:
            named = {"staff": "qualification", "reference": "client_name"}.get(given.kind, "name")
            label = str(given.line.get(named) or TABLES[given.kind].title)
            try:
                form = profile_lines.form_of(given.kind, given.line)
                profile_lines.write(
                    self.db, self.org, self.user, given.kind, form, given.into, self.storage
                )
            except (ApiError, RequestValidationError) as exc:
                self.fail(label, _message(exc, given.kind))
            else:
                self.out.lines += 1


def save_for_bid(
    db: Session, org: Organization, user: User, bid: Bid, data: WordSaveIn, storage: ObjectStorage
) -> WordSavedOut:
    """The lists go to the profile, the answers to this dossier (and to the profile when asked)."""
    saving = _Saving(db, org, user, data, storage)
    saving.lines()
    desk = Desk(db, org, user, bid, storage)
    names = {row.key: row.label for row in desk.board.rows}
    said: list[str] = []
    for one in data.answers:
        try:
            desk.say(one.key, one.answer)
            said.append(one.key)
        except ApiError as exc:
            saving.fail(names.get(one.key, one.key), exc.message)
    saving.out.answers, saving.out.left = len(said), list(dict.fromkeys(desk.left))
    if data.keep and said:
        desk = Desk(db, org, user, bid, storage)
        for row in [r for r in desk.board.rows if r.key in said and r.keep_in and not r.kept]:
            try:
                desk.keep(row.key, True)
            except ApiError as exc:
                saving.fail(row.label, exc.message)
    return saving.out


def save_for_profile(
    db: Session, org: Organization, user: User, data: WordSaveIn, storage: ObjectStorage
) -> WordSavedOut:
    saving = _Saving(db, org, user, data, storage)
    saving.lines()
    known = _profile_asks(db, org, user.can_see_prices)
    for one in data.answers:
        label = known[one.key][1].label if one.key in known else one.key
        try:
            if one.key not in known:
                raise ApiError(404, "unknown_row", "Cette question n'existe plus.")
            if one.key.startswith(COMMITMENT):
                commit_to(db, user, one.key.removeprefix(COMMITMENT), one.answer)
            else:
                line = one.key.removeprefix(LINE)
                change = profile_change(line, one.answer)
                if change is None:
                    raise unfiled(line, label)
                file_in_profile(db, org, user, change)
                db.commit()
        except ApiError as exc:
            saving.fail(label, exc.message)
        else:
            saving.out.answers += 1
    return saving.out
