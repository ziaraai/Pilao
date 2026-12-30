"""The step « À remplir » (US-4.13, ADR-100): one table of what the company has, what is missing
and what is to confirm, computed when read, without the AI.

Its rows are what almost every tender asks, what this DCE asks (the requirements of its
analysis), what the drafted memoir still asks (its ``[À COMPLÉTER : …]``, ADR-048) and the
promises with a figure it makes. A marker that repeats a question goes in its row: nothing is
asked twice. Once the memoir is drafted, a usual question it does not ask no longer waits."""

from collections import defaultdict
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import ApiError
from app.db.models import (
    Bid,
    BidAnswer,
    CompanyFact,
    CompanyPerson,
    CompanyProduct,
    CompanyProfile,
    CompanyReference,
    DceFile,
    Equipment,
    MemoirSection,
    Organization,
    Requirement,
)
from app.domain.essentials import USUAL_COMMITMENTS
from app.domain.form_lines import (
    ADDRESS,
    HEADCOUNT,
    LEGAL_FORM,
    PHONE,
    SIGNATORY,
    goes_to_profile,
    hint,
)
from app.domain.headcount import doubtful, notice, people
from app.domain.memoir_checks import marker_key
from app.domain.missing import MissingKind, classify
from app.domain.promises import already_promised, measures
from app.domain.to_fill import (
    NOISE,
    QUESTIONS,
    THEMES,
    Asked,
    Question,
    Theme,
    asked_by,
    kept_elsewhere,
    noisy,
    promise_in,
    question_of,
    this_tender_only,
)
from app.domain.vault import paris_today
from app.exports.dc_forms import is_turnover
from app.modules import has_module
from app.schemas.bids import SourceOut
from app.schemas.missing import MissingFillOut, MissingSectionOut
from app.schemas.to_fill import AskedOut, Origin, ToFillOut, ToFillRowOut
from app.services import company_data as facts
from app.services import headcount, missing
from app.services.bid_answers import COMMITMENT, FLAGGED, answers_of, promise_key, promises_in
from app.services.documents import latest_analysis
from app.services.missing import MissingItem
from app.services.vault import certificates

MEANS, REFERENCES = "/profil?onglet=moyens", "/profil?onglet=references"
STOCK, TEAM, VAULT = "/crm/stock", "/crm/equipe", "/coffre-fort"
REVENUES = tuple(f"chiffre d'affaires N-{n}" for n in (1, 2, 3))
LINES = {marker_key(text): text for text in (LEGAL_FORM, ADDRESS, PHONE, SIGNATORY, *REVENUES)}
TOTAL = marker_key(HEADCOUNT)
_TABS = {"identite": "identité", "chiffre-affaires": "chiffre d'affaires", "moyens": "équipe"}
THEME_OF: dict[MissingKind, Theme] = {
    "staff": "team",
    "equipment": "means",
    "certification": "trainings",
    "reference": "references",
    "identity": "company",
    "tender": "market",
}
SHOWN = 6  # machines or products named in a row
CITED = 3  # references a memoir usually shows


@dataclass(frozen=True)
class Given:
    """What the profile, the CRM or the vault gives to a question."""

    value: str | None
    origin: Origin = "profile"
    change: str | None = None
    warning: str | None = None
    enough: bool = True


def _number(n: int) -> str:
    return f"{n:,}".replace(",", " ")


def _list(names: Sequence[str]) -> str:
    more = len(names) - SHOWN
    return ", ".join(names[:SHOWN]) + (f" et {more} autres" if more > 0 else "")


def person_text(p: CompanyPerson) -> str:
    years = ""
    if p.years_total:
        years = f"{p.years_total} ans d'expérience"
        years += f" dont {p.years_company} dans l'entreprise" if p.years_company else ""
    elif p.years_company:
        years = f"{p.years_company} ans dans l'entreprise"
    return ", ".join(x for x in (p.name, p.job_title, years) if x)


def article_name(item: Equipment | CompanyProduct) -> str:
    return " ".join(x for x in (item.name, item.brand, item.model) if x)


def _reference(r: CompanyReference) -> str:
    known = [str(r.year) if r.year else "", f"{_number(r.surface_m2)} m²" if r.surface_m2 else ""]
    detail = ", ".join(x for x in known if x)
    return r.client_name + (f" ({detail})" if detail else "")


def identity_of(org: Organization, profile: CompanyProfile | None) -> dict[str, str | None]:
    """What DC1 and DC2 say of the company, as the profile holds it."""
    address = " ".join(x for x in (org.address_line, org.postal_code, org.city) if x)
    signs = ", ".join(x for x in (org.signatory_name, org.signatory_role) if x)
    years = (
        (profile.revenue_y1_cents, profile.revenue_y2_cents, profile.revenue_y3_cents)
        if profile
        else (None, None, None)
    )
    return {
        LEGAL_FORM: org.legal_form,
        ADDRESS: address or None,
        PHONE: org.phone,
        SIGNATORY: signs if org.signatory_name else None,
    } | {
        text: None if cents is None else f"{_number(cents // 100)} € HT"
        for text, cents in zip(REVENUES, years, strict=True)
    }


def line_label(text: str) -> str:
    """« téléphone (Profil > Identité) » is « Téléphone »."""
    label = text.split(" (")[0]
    return label[:1].upper() + label[1:]


class Board:
    """The table of one dossier, for one account."""

    def __init__(self, db: Session, bid: Bid, sees_prices: bool) -> None:
        self.db, self.bid, self.sees_prices = db, bid, sees_prices
        self.org = db.get_one(Organization, bid.org_id)
        self.memoir = missing.latest_memoir(db, bid)
        self.items: list[MissingItem] = missing.items_of(db, bid, self.memoir)
        self.busy = missing.memoir_busy(db, self.memoir)
        self.sections: list[MemoirSection] = (
            missing.sections_of(db, self.memoir) if self.memoir else []
        )
        self.drafted = self.memoir is not None and self.memoir.status in ("ready", "exported")
        self.analysis = latest_analysis(db, bid) if bid.kind == "tender" else None
        self.answers: dict[str, BidAnswer] = {}
        self.rows: list[ToFillRowOut] = list(self._all()) if self.analysis else []
        self.rows.sort(key=lambda row: THEMES.index(row.theme))

    def count(self, state: str) -> int:
        return sum(row.state == state for row in self.rows)

    def row(self, key: str) -> ToFillRowOut:
        found = next((row for row in self.rows if row.key == key), None)
        if found is None:
            raise ApiError(404, "unknown_row", "Cette ligne a changé. Rechargez la page.")
        return found

    def out(self) -> ToFillOut:
        return ToFillOut(
            memoir_id=self.memoir.id if self.memoir else None,
            memoir_busy=self.busy,
            drafted=self.drafted,
            rows=self.rows,
        )

    # ---------- what is read --------------------------------------------------------------

    def _read(self) -> None:
        db = self.db
        self.answers = answers_of(db, self.bid)
        self.asked = asked_by(self._sentences())
        self.people = facts.people(db)
        self.team = headcount.team_of(db, self.org)
        # the total the company gives once: a question only when its lines do not say it
        self.asks_total = self.team.total is not None or doubtful(self.team)
        self.equipment = db.scalars(select(Equipment).order_by(Equipment.created_at)).all()
        self.products = db.scalars(select(CompanyProduct).order_by(CompanyProduct.created_at)).all()
        self.facts = db.scalars(select(CompanyFact).order_by(CompanyFact.created_at)).all()
        self.profile = db.scalar(select(CompanyProfile))
        self.crm = has_module(self.org, "crm")
        cited = (
            select(CompanyReference)
            .where(facts.CITABLE)
            .order_by(CompanyReference.year.desc().nulls_last(), CompanyReference.created_at)
        )
        if self.memoir is not None and self.memoir.reference_ids:
            cited = cited.where(CompanyReference.id.in_(self.memoir.reference_ids))
        self.references = db.scalars(cited.limit(CITED)).all()
        self.fills = missing.fills_of(db, self.memoir)

    def _sentences(self) -> list[Asked]:
        """What the DCE asks, as the analysis read it, each with its source."""
        assert self.analysis is not None
        self.files = {
            f.path: f.id
            for f in self.db.scalars(
                select(DceFile).where(DceFile.dce_version_id == self.analysis.dce_version_id)
            )
        }
        paths = {file_id: path for path, file_id in self.files.items()}
        rows = self.db.scalars(
            select(Requirement)
            .where(Requirement.dce_analysis_id == self.analysis.id)
            .order_by(Requirement.position)
        )
        wanted = [
            Asked(r.text, paths.get(r.source_file_id) if r.source_file_id else None, r.page)
            for r in rows
        ]
        for doc in (self.analysis.data or {}).get("required_documents") or []:
            source = doc.get("source") or {}
            wanted.append(Asked(str(doc.get("name") or ""), source.get("file"), source.get("page")))
        return wanted

    # ---------- what the company has --------------------------------------------------------

    def _person(self, role: str) -> Given | None:
        found = [p for p in self.people if p.role == role]
        if not found:
            return None
        silent = [p.name for p in found if not p.agreed]
        warning = (
            f"Accord à demander : {', '.join(silent)}. Sans lui, le mémoire dit son expérience, "
            "jamais son nom."
            if silent
            else None
        )
        return Given("; ".join(map(person_text, found)), change=MEANS, warning=warning)

    def _staff(self) -> Given | None:
        rows = facts.staff(self.db)
        if not rows:
            return None
        team = self.crm and all(r.origin for r in rows)
        text = ", ".join(f"{r.count} {r.qualification}" for r in rows)
        return Given(
            text, "team" if team else "profile", TEAM if team else MEANS, notice(self.team)
        )

    def _articles(self, rows: Sequence[Equipment | CompanyProduct]) -> Given | None:
        if not rows:
            return None
        names = [
            f"{q} {article_name(r)}" if (q := getattr(r, "quantity", None)) else article_name(r)
            for r in rows
        ]
        stock = self.crm and all(r.origin for r in rows)
        return Given(_list(names), "stock" if stock else "profile", STOCK if stock else MEANS)

    def _works(self) -> Given | None:
        if not self.references:
            return None
        text = ", ".join(map(_reference, self.references))
        return Given(text, change=REFERENCES, enough=len(self.references) >= CITED)

    def _training(self, question: Question, today: date) -> Given:
        """Counted from the certificates in date; one that expired is said, never proposed."""
        held: dict[str, tuple[str, set[str]]] = defaultdict(lambda: ("", set()))
        gone: list[tuple[str, date]] = []
        for doc, usable in certificates(self.db, self.org, today):
            if not Asked(doc.training or "", None, None).about(question):
                continue
            if usable:
                name, who = held[marker_key(doc.training or "")]
                who.add(marker_key(doc.person_name or ""))
                held[marker_key(doc.training or "")] = (name or doc.training or "", who)
            elif doc.valid_until and doc.valid_until < today:
                gone.append((doc.person_name or "une personne", doc.valid_until))
        valid = set().union(*(who for _, who in held.values()))
        late = [
            f"{name}, attestation expirée le {until:%d/%m/%Y}"
            for name, until in gone
            if marker_key(name) not in valid
        ]
        return Given(
            ", ".join(
                f"{name} : {len(who)} personne{'s' if len(who) > 1 else ''}"
                for name, who in held.values()
            )
            or None,
            "vault",
            VAULT,
            f"{' ; '.join(late)} : elle n'est plus proposée." if late else None,
            enough=bool(held),
        )

    def _fact(self, key: str, label: str) -> Given | None:
        """What the company keeps in its profile: a usual promise, or one of its own words."""
        for f in self.facts:
            if (
                f"commitment:{f.key}" == key
                or marker_key(f.label) == marker_key(label)
                or (key in QUESTIONS and question_of(f.label) == key)
            ):
                return Given(f.value)
        return None

    def _given(self, key: str, question: Question) -> Given | None:
        if key in ("site_manager", "deputy"):
            return self._person(key)
        match question.form:
            case "vault":
                return self._training(question, paris_today())
            case "staff":
                return self._staff()
            case "reference":
                return self._works()
            case "equipment":
                return self._articles(self.equipment)
            case "product":
                return self._articles(self.products)
            case _:
                return self._fact(key, question.label)

    # ---------- the rows ----------------------------------------------------------------------

    def _all(self) -> Iterator[ToFillRowOut]:
        self._read()
        filed: dict[str, list[MissingItem]] = defaultdict(list)
        own: list[MissingItem] = []
        for item in self.items:
            if not self.sees_prices and is_turnover(item.key):
                continue
            line = item.key in LINES or (item.key == TOTAL and self.asks_total)
            key = f"line:{item.key}" if line else question_of(item.text)
            filed[key].append(item) if key else own.append(item)
        for key, question in QUESTIONS.items():
            yield from self._question(key, question, filed.get(key, []))
        yield from self._contacts()
        yield from self._noises()
        yield from self._lines(filed)
        yield from self._markers(own)
        yield from self._promises()

    def _row(
        self,
        key: str,
        theme: Theme,
        label: str,
        given: Given | None,
        items: Sequence[MissingItem] = (),
        keep_in: str | None = None,
        **more: object,
    ) -> ToFillRowOut:
        """The value said for this dossier, or the one the company has, or a question. The
        memoir may still ask what is known since: then it is proposed."""
        said = self.answers.get(key)
        if said is not None and not (said.kept and given and given.value):
            given = Given(said.value, "dossier")
        value = given.value if given else None
        waits = bool(items)
        state = "todo"
        if given and value and given.enough:
            named = not (waits and given.warning)  # no name is written without the agreement
            state = ("ask" if waits else "ok") if named else "todo"
        sections = {s.id: s.title for item in items for s in item.sections}
        return ToFillRowOut.model_validate(
            {
                "key": key,
                "theme": theme,
                "label": label,
                "state": state,
                "value": value,
                "origin": given.origin if given and value else None,
                "change": given.change if given else None,
                "warning": given.warning if given else None,
                "keep_in": keep_in,
                "kept": said.kept if said else None,
                "sections": [{"id": i, "title": title} for i, title in sections.items()],
                "markers": [item.key for item in items],
                "documents": sorted({d for item in items for d in item.documents}),
                **more,
            }
        )

    def _question(
        self, key: str, question: Question, items: Sequence[MissingItem]
    ) -> Iterator[ToFillRowOut]:
        given = self._given(key, question)
        promised = question.keep == "commitment" and given is not None
        wanted = question.asked is None or key in self.asked or promised
        if not (wanted or items or key in self.answers):
            return
        row = self._row(
            key,
            question.theme,
            question.label,
            given,
            items,
            kept_elsewhere(key),
            help=question.help,
            example=question.example,
            form=question.form,
            asked=self._source(key),
        )
        if row.state != "todo" or items or not self.drafted:
            yield row

    def _source(self, key: str) -> AskedOut | None:
        found = self.asked.get(key)
        if found is None:
            return None
        file_id = self.files.get(found.file or "")
        source = (
            SourceOut(file=found.file, page=found.page, dce_file_id=file_id)
            if found.file and file_id
            else None
        )
        return AskedOut(text=found.text, source=source)

    def _contacts(self) -> Iterator[ToFillRowOut]:
        """Who the buyer may call for each work shown: never written without their agreement."""
        for r in self.references:
            agreed = r.citation == "yes"
            if self.drafted and not (agreed and r.contact):
                continue
            yield ToFillRowOut(
                key=f"contact:{r.id}",
                theme="references",
                label=f"Contact : {r.client_name}",
                state="todo" if not r.contact else "ok" if agreed else "ask",
                value=r.contact,
                origin="profile" if r.contact else None,
                help="Le nom et le téléphone de la personne que l'acheteur peut appeler. En "
                "répondant, vous confirmez que ce client est d'accord.",
                example="Mme Roux, 04 78 00 00 01",
                change=REFERENCES,
                keep_in="Profil, références",
            )

    def _noises(self) -> Iterator[ToFillRowOut]:
        if NOISE not in self.asked:
            return
        for machine in self.equipment:
            known = machine.noise_db is not None
            if not known and (
                self.drafted or not noisy(f"{machine.name} {machine.category or ''}")
            ):
                continue
            stock = self.crm and machine.origin is not None
            yield ToFillRowOut(
                key=f"noise:{machine.id}",
                theme="means",
                label=f"Niveau de bruit : {article_name(machine)}",
                state="ok" if known else "todo",
                value=f"{machine.noise_db} dB(A)" if known else None,
                origin=("stock" if stock else "profile") if known else None,
                help="Le chiffre en dB(A) est écrit sur l'étiquette de la machine ou dans sa notice.",
                example="66 dB(A)",
                change=STOCK if stock else MEANS,
                keep_in="CRM, stock" if stock else "Profil, matériel",
                asked=self._source(NOISE),
            )

    def _lines(self, filed: dict[str, list[MissingItem]]) -> Iterator[ToFillRowOut]:
        """What DC1 and DC2 say of the company: the answer is the one of the step Documents."""
        asked = identity_of(self.org, self.profile)
        if self.asks_total:
            asked[HEADCOUNT] = None if self.team.total is None else people(self.team.total)
        for text, value in asked.items():
            line, turnover = marker_key(text), text in REVENUES
            if turnover and not self.sees_prices:
                continue
            here, known = self.bid.document_answers.get(line), hint(line)
            total = text == HEADCOUNT
            tab = "chiffre-affaires" if turnover else "moyens" if total else "identite"
            items = filed.get(f"line:{line}", [])
            given = (
                Given(here, "dossier")
                if here
                else Given(value, change=f"/profil?onglet={tab}") if value else None
            )
            row = self._row(
                f"line:{line}",
                "team" if total else "company",
                line_label(text),
                given,
                items,
                f"Profil, {_TABS[tab]}",
                help=known.help if known else None,
                example=known.example.removeprefix("ex. ") if known and known.example else None,
            )
            if row.state != "todo" or items or not self.drafted:
                yield row

    def _markers(self, items: Sequence[MissingItem]) -> Iterator[ToFillRowOut]:
        """What the memoir asks by itself, then what was answered there."""
        here = set()
        for item in items:
            key, kind = f"marker:{item.key}", item.kind or "tender"
            here.add(key)
            fill = self.fills.get(item.key)
            yield self._row(
                key,
                THEME_OF[kind],
                item.text,
                self._fact(key, item.text),
                [item],
                marker_kept_in(item.text),
                kind=kind,
                fill=(
                    MissingFillOut(status=fill.status, outcome=fill.outcome, error=fill.error)
                    if fill
                    else None
                ),
            )
        for key, said in self.answers.items():
            if key.startswith("marker:") and key not in here:
                yield self._answered(said, marker_kept_in(said.label), classify(said.label))

    def _answered(
        self, said: BidAnswer, keep_in: str | None, kind: MissingKind | None = None
    ) -> ToFillRowOut:
        return ToFillRowOut.model_validate(
            {
                "key": said.key,
                "theme": said.theme,
                "label": said.label,
                "state": "ok",
                "value": said.value,
                "origin": "dossier",
                "keep_in": keep_in,
                "kept": said.kept,
                "kind": kind,
            }
        )

    def _promises(self) -> Iterator[ToFillRowOut]:
        """The promises with a figure the memoir makes: the company's to accept, once each."""
        rows = list(self.answers.values())
        held = [
            *facts.promises_in(self.facts),
            *promises_in(r for r in rows if r.key.startswith(COMMITMENT)),
        ]
        found: dict[str, tuple[str, dict[str, str]]] = {}
        for section, text in promised_in(self.sections):
            if not already_promised(text[:FLAGGED], held):
                _, chapters = found.setdefault(promise_key(text), (text, {}))
                chapters[str(section.id)] = section.title
        for key, (text, chapters) in found.items():
            usual = promise_in(text)
            label = USUAL_COMMITMENTS[usual[0]].label if usual else "Engagement du mémoire"
            said = self.answers.get(key)
            yield ToFillRowOut(
                key=key,
                theme="commitments",
                label=label,
                state="ok" if said else "ask",
                value=said.value if said else text,
                origin="dossier" if said else "memoir",
                keep_in="Profil, engagements" if usual else None,
                kept=said.kept if said else None,
                sections=[
                    MissingSectionOut.model_validate({"id": i, "title": title})
                    for i, title in chapters.items()
                ],
            )


def promised_in(sections: Sequence[MemoirSection]) -> Iterator[tuple[MemoirSection, str]]:
    """The sentences of the memoir that promise a figure."""
    for section in sections:
        for flag in section.flags:
            sentence = str(flag.get("term") or "")
            if flag.get("type") == "commitment" and measures(sentence):
                yield section, sentence


def marker_kept_in(marker: str) -> str | None:
    if goes_to_profile(marker_key(marker)):
        return "Profil, identité"
    return None if this_tender_only(marker) else "Profil, autres informations"


def table(db: Session, bid: Bid, sees_prices: bool) -> ToFillOut:
    return Board(db, bid, sees_prices).out()
