"""What is missing in DC1, DC2 and the other pre-filled documents, answered (ADR-078).

An answer is kept with the dossier (``bids.document_answers``) and written in every document
that asks for it, which is made again at once; the ZIP reads the same answers. A line of the
company's profile (address, signatory, turnover…) can be kept there instead: it then serves every
dossier. The memoir, when it asks the same thing, gets the same answer.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass

from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.core.deps import prices_hidden
from app.core.errors import ApiError
from app.db.models import AuditLog, Bid, GeneratedDocument, Organization, User
from app.domain.assistant import storable
from app.domain.form_lines import AMOUNT, VAT_RATE, euro_cents, hint, profile_change, rate_bp
from app.domain.memoir_checks import marker_key
from app.exports.commitment_fill import money, percent
from app.exports.dc_forms import FORMS, is_turnover
from app.exports.docx_builder import Line
from app.schemas.profile import CompanyIn
from app.services import headcount, missing
from app.services.crm_billing_settings import save_identity
from app.services.documents import form_data
from app.services.profile import get_or_create_profile, refresh_completeness, update_company
from app.storage.objects import ObjectStorage

GONE = "Cette ligne n'est plus dans les documents. Régénérez le document, puis réessayez."
UNFILED = (
    "« {label} » n'est pas écrit comme dans le profil{example}. Corrigez, ou gardez la réponse "
    "pour ce dossier seulement."
)


AMOUNT_KEY = marker_key(AMOUNT)
RATE_KEY = marker_key(VAT_RATE)


@dataclass(frozen=True)
class Said:
    key: str
    text: str | None  # None: the answer is taken back
    keep: bool = False  # in the profile, for every dossier


def lines_of(doc: GeneratedDocument) -> list[Line]:
    """The lines of a document as it was made; before ADR-078, only what it lacked is known."""
    stored = (doc.meta or {}).get("lines")
    if stored is None:
        return [Line(marker_key(t), t, t[:1].upper() + t[1:], None) for t in doc.to_complete]
    return [Line(**{**line, "options": tuple(line["options"])}) for line in stored]


def is_amount(key: str) -> bool:
    """The amount of the offer, or the turnover: not for an account without the prices."""
    return key == AMOUNT_KEY or is_turnover(key)


def shown_lines(doc: GeneratedDocument, sees_prices: bool) -> list[Line]:
    return [line for line in lines_of(doc) if sees_prices or not is_amount(line.key)]


def all_lines(
    db: Session, org: Organization, user: User, bid: Bid, storage: ObjectStorage
) -> dict[str, Line]:
    """Every line the six documents would hold today, made or not."""
    data = form_data(db, org, user.email, bid, storage)
    return {key: line for _, build in FORMS.values() for key, line in build(data).lines.items()}


def _option(said: str, line: Line) -> str:
    """The box meant by ``said``: its own words, or words that only one box has."""
    wanted = marker_key(said)
    keys = {option: marker_key(option) for option in line.options}
    same = [o for o, key in keys.items() if key == wanted]
    near = same or [o for o, key in keys.items() if wanted and f" {wanted} " in f" {key} "]
    if len(near) != 1:
        choices = " ; ".join(f"« {o} »" for o in line.options)
        raise ApiError(422, "unknown_option", f"« {line.label} » : choisissez parmi {choices}.")
    return near[0]


def checked(line: Line, text: str) -> str:
    """The answer as the document will say it: clean, or the words of the boxes ticked."""
    text = str(storable(text)).strip()
    if not text:
        raise ApiError(422, "empty_answer", "Écrivez la réponse avant de valider.")
    if line.key == AMOUNT_KEY:
        cents = euro_cents(text)
        if not cents:
            raise ApiError(422, "not_an_amount", "Écrivez le montant HT en euros, ex. 48 250,00 €.")
        return money(cents)
    if line.key == RATE_KEY:
        rate = rate_bp(text)
        if rate is None:
            raise ApiError(422, "not_a_rate", "Écrivez le taux de TVA, ex. 20 %.")
        return percent(rate)
    if not line.options:
        return text
    parts = [p for p in re.split(r"[\n;]", text) if p.strip()] if line.several else [text]
    ticked = {_option(part, line) for part in parts}
    return "\n".join(o for o in line.options if o in ticked)


def file_in_profile(
    db: Session, org: Organization, user: User, change: dict[str, str | int]
) -> None:
    company = {k: v for k, v in change.items() if k in CompanyIn.model_fields}
    if company:
        known = {k: getattr(org, k) for k in CompanyIn.model_fields}
        update_company(db, org, user.id, CompanyIn.model_validate(known | company))
    if naf := change.get("naf_code"):
        org.naf_code = str(naf)
    if (total := change.get("headcount")) is not None:
        headcount.keep_total(db, org, user, int(total))
    billing = {k: str(v) for k, v in change.items() if k in ("capital", "registry")}
    if billing:
        save_identity(db, user, billing)
    revenues = {k: v for k, v in change.items() if k.startswith(("revenue_", "activity_"))}
    if revenues:
        profile = get_or_create_profile(db, org)
        for field, cents in revenues.items():
            setattr(profile, field, cents)
        db.add(
            AuditLog(
                user_id=user.id, action="update", entity="company_profile", entity_id=profile.id
            )
        )
    refresh_completeness(db, org)


def unfiled(key: str, label: str) -> ApiError:
    known = hint(key)
    shown = f" ({known.example})" if known and known.example else ""
    return ApiError(422, "not_for_profile", UNFILED.format(label=label, example=shown))


def fill(
    db: Session,
    org: Organization,
    user: User,
    bid: Bid,
    said: Sequence[Said],
    storage: ObjectStorage,
) -> list[GeneratedDocument]:
    """Write the answers in the documents already made, and give back the ones made again. All
    the answers are good, or nothing changes."""
    made = missing.made_documents(db, bid)
    asked_in = [(doc, {line.key: line for line in lines_of(doc)}) for doc in made]
    lines = all_lines(db, org, user, bid, storage)
    for doc, asked in asked_in:
        if doc.kind not in FORMS:  # the buyer's act: what it asks is known once it is filled
            lines = asked | lines
    if any(is_amount(s.key) for s in said) and not user.can_see_prices:
        raise prices_hidden()
    if any(s.key not in lines for s in said):
        raise ApiError(404, "unknown_line", GONE)
    here: dict[str, str | None] = {}
    change: dict[str, str | int] = {}
    for s in said:
        line = lines[s.key]
        text = None if s.text is None else checked(line, s.text)
        here[s.key] = text
        if s.keep and text is not None:
            filed = profile_change(s.key, text)
            if filed is None:
                raise unfiled(line.key, line.label)
            change |= filed
            here[s.key] = None  # one place only: the profile
    if change:
        try:
            file_in_profile(db, org, user, change)
        except ValidationError as exc:
            field = str(exc.errors()[0]["loc"][0])
            wrong = next(s for s in said if field in (profile_change(s.key, s.text or "") or {}))
            raise unfiled(wrong.key, lines[wrong.key].label) from exc
    # two people answering at once: the second one waits here, and both answers stay
    locked = db.get_one(Bid, bid.id, with_for_update=True, populate_existing=True)
    answers = dict(locked.document_answers)
    for key, text in here.items():
        answers.pop(key, None)
        if text is not None:
            answers[key] = text
    locked.document_answers = answers
    db.add(
        AuditLog(
            user_id=user.id,
            action="answer_document_line",
            entity="bid",
            entity_id=bid.id,
            meta={"keys": sorted(here), "profile": sorted(change)},
        )
    )
    db.commit()
    again = [doc for doc, asked in asked_in if change or asked.keys() & here.keys()]
    return missing.make_again(db, org, user, locked, again, storage)


def answer(
    db: Session,
    org: Organization,
    user: User,
    bid: Bid,
    said: Sequence[Said],
    storage: ObjectStorage,
) -> list[GeneratedDocument]:
    """The documents, and the memoir when it asks the same thing (unless it is being drafted:
    « Ce qu'il manque » still asks it there)."""
    redone = fill(db, org, user, bid, said, storage)
    if missing.memoir_busy(db, missing.latest_memoir(db, bid)):
        return redone
    asked = {item.key for item in missing.missing_for_bid(db, bid).items if item.sections}
    for s in said:
        if s.text is not None and s.key in asked:
            missing.answer_marker(db, user, bid, s.key, s.text)
    return redone
