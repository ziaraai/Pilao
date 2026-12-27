"""Answering in the step « À remplir » (US-4.8, ADR-100), without the AI.

An answer is kept with the dossier (``bid_answers``), written where the memoir asks it and in the
documents that ask the same thing, then kept in the profile only on a click. Changed, it is
changed where Pilao wrote it; a chapter edited by hand meanwhile is left alone and named."""

import re
import uuid
from collections.abc import Sequence

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import ApiError
from app.db.models import (
    AuditLog,
    Bid,
    BidAnswer,
    CompanyFact,
    CompanyPerson,
    CompanyReference,
    CrmProduct,
    Equipment,
    MemoirSection,
    Organization,
    User,
)
from app.domain.assistant import storable
from app.domain.form_lines import goes_to_profile, profile_change
from app.domain.memoir_checks import marker_key
from app.domain.missing import answer as put
from app.domain.missing import markers
from app.domain.to_fill import change_promise, person_said, promise_in, swap
from app.modules import has_module
from app.schemas.profile import EquipmentIn, FactIn, PersonIn, ReferenceIn
from app.schemas.to_fill import ToFillRowOut
from app.services import document_answers, missing, profile_sources
from app.services.bid_answers import COMMITMENT, PROMISE, promise_key
from app.services.company_facts import commit_to
from app.services.document_answers import Said
from app.services.profile import add_item, audit, change_item
from app.services.to_fill import Board
from app.storage.objects import ObjectStorage

LINE, MARKER, CONTACT, NOISE = "line:", "marker:", "contact:", "noise:"
PEOPLE = ("site_manager", "deputy")
# the lines of DC2 and of the staff list that ask who works on the market
STAFF_LINES = (
    "effectif affecté (Profil > Moyens humains)",
    "personnel affecté au marché (Profil > Moyens humains)",
)


class Desk:
    """One account answering in one dossier."""

    def __init__(
        self, db: Session, org: Organization, user: User, bid: Bid, storage: ObjectStorage
    ) -> None:
        self.db, self.org, self.user, self.bid, self.storage = db, org, user, bid, storage
        self.board = Board(db, bid, user.can_see_prices)
        self.left: list[str] = []  # chapters where the former answer is still written

    # ---------- answering ------------------------------------------------------------------

    def say(self, key: str, answer: str) -> None:
        row = self.board.row(key)
        text = str(storable(answer)).strip()
        if not text:
            raise ApiError(422, "empty_answer", "Écrivez la réponse avant de valider.")
        if row.form != "words":
            raise ApiError(
                422,
                "add_a_line",
                "Ajoutez une ligne dans le profil ou un fichier dans le coffre-fort.",
            )
        if key.startswith(CONTACT):
            self._contact(key, text)
        elif key.startswith(NOISE):
            self._noise(key, text)
        elif key.startswith(PROMISE):
            self._promise(row, text)
        else:
            self._answer(row, text)
        self._done("answer", key)

    def accept(self, keys: Sequence[str]) -> None:
        """« J'accepte »: the promise as the memoir makes it, or what the profile gives now."""
        rows = [r for r in self.board.rows if r.key in keys and r.state == "ask" and r.value]
        if not rows:
            raise ApiError(409, "stale", "Ces lignes ont changé. Rechargez la page.")
        for row in rows:
            assert row.value
            if row.key.startswith(CONTACT):
                self._contact(row.key, row.value)
            elif row.key.startswith(PROMISE):
                self._keep_here(row, row.value)
            else:
                if self.board.busy:
                    raise ApiError(409, "memoir_busy", missing.BUSY_MESSAGE)
                kept = True if row.origin != "dossier" else row.kept
                self._keep_here(row, row.value, kept).written = self._write(row, row.value)
            self._done("accept", row.key)

    def _done(self, action: str, key: str) -> None:
        self.db.add(
            AuditLog(
                user_id=self.user.id,
                action=f"{action}_to_fill",
                entity="bid",
                entity_id=self.bid.id,
                meta={"key": key},
            )
        )
        self.db.commit()

    def _answer(self, row: ToFillRowOut, text: str) -> None:
        if row.key.startswith(LINE):
            line = row.key.removeprefix(LINE)
            said = [Said(line, text)]
            document_answers.fill(self.db, self.org, self.user, self.bid, said, self.storage)
        else:
            asked = [*row.markers, *map(marker_key, STAFF_LINES if row.key == "agents" else ())]
            self._in_documents(asked, text)
        written = {} if self.board.busy else self._write(row, text)
        self._keep_here(row, text).written = written

    def _keep_here(self, row: ToFillRowOut, text: str, kept: bool | None = None) -> BidAnswer:
        """The answer of this dossier; « Garder ? » is asked again for another one."""
        said = self.board.answers.get(row.key)
        if said is None:
            said = BidAnswer(bid_id=self.bid.id, key=row.key, theme=row.theme, label=row.label)
            self.db.add(said)
        said.value = text
        said.kept = kept if row.keep_in else False
        return said

    def _in_documents(self, keys: Sequence[str], text: str) -> None:
        """DC1, DC2 and the lists that ask the same thing are filled too, made or not yet."""
        if not keys:
            return
        lines = document_answers.all_lines(self.db, self.org, self.user, self.bid, self.storage)
        made = missing.made_documents(self.db, self.bid)
        asked = {marker_key(t) for doc in made for t in doc.to_complete} | {
            key
            for key, line in lines.items()
            if not line.options and (line.value is None or line.answered)
        }
        if said := [Said(key, text) for key in dict.fromkeys(keys) if key in asked]:
            document_answers.fill(self.db, self.org, self.user, self.bid, said, self.storage)

    # ---------- the memoir -------------------------------------------------------------------

    def _write(self, row: ToFillRowOut, text: str) -> dict[str, int]:
        """The answer in the chapters: at the place of the markers, and of the former answer.
        Gives how many times each chapter holds it."""
        memoir, before = self.board.memoir, self.board.answers.get(row.key)
        if memoir is None:
            return {}
        former, places = (before.value, dict(before.written)) if before else (None, {})
        promise = row.key.removeprefix(COMMITMENT) if row.key.startswith(COMMITMENT) else None
        written: dict[str, int] = {}

        def change(section: MemoirSection) -> str:
            body, times = section.content_md or "", 0
            if former and former != text and (n := places.get(str(section.id), 0)):
                swapped = swap(body, former, text, n)
                if swapped is None:
                    self.left.append(section.title)
                else:
                    body, times = swapped, n
            elif former == text:
                times = places.get(str(section.id), 0)
            for key in row.markers:
                times += sum(m.key == key for m in markers(body))
                body = put(body, key, text)
            if promise and row.value:
                body = change_promise(body, promise, row.value, text)
            if times:
                written[str(section.id)] = times
            return body

        missing.rewrite(self.db, self.user, memoir, change, "answer_to_fill", row.key)
        return written

    def _promise(self, row: ToFillRowOut, text: str) -> None:
        """Another sentence than the memoir's: it takes its place, and a usual promise has the
        same figure in every chapter."""
        memoir, former = self.board.memoir, promise_in(row.value or "")
        now = promise_in(text)
        if memoir is None:
            return

        def change(section: MemoirSection) -> str:
            body = section.content_md or ""
            for flag in section.flags:
                sentence = str(flag.get("term") or "")
                if flag.get("type") != "commitment" or not sentence:
                    continue
                if sentence == row.value or (not former and promise_key(sentence) == row.key):
                    body = body.replace(sentence, text)
            if former and now and former[0] == now[0]:
                body = change_promise(body, former[0], former[1], now[1])
            return body

        missing.rewrite(self.db, self.user, memoir, change, "answer_to_fill", row.key)
        if (before := self.board.answers.pop(row.key, None)) is not None:
            self.db.delete(before)
            self.db.flush()
        said = self.board.answers.get(promise_key(text)) or BidAnswer(
            bid_id=self.bid.id, key=promise_key(text), theme=row.theme, label=row.label
        )
        said.value, said.kept = text, None if now else False
        self.db.add(said)

    # ---------- a line of the profile ---------------------------------------------------------

    def _contact(self, key: str, text: str) -> None:
        work = self.db.get_one(CompanyReference, uuid.UUID(key.removeprefix(CONTACT)))
        known = {"client_name": work.client_name, "client_type": work.client_type}
        data = {**known, "title": work.title, "contact": text, "citation": "yes"}
        change_item(self.db, self.org, self.user, work, ReferenceIn.model_validate(data))

    def _noise(self, key: str, text: str) -> None:
        machine = self.db.get_one(Equipment, uuid.UUID(key.removeprefix(NOISE)))
        found = re.fullmatch(r"\s*(\d{2,3})(?:[.,]\d+)?\s*(?:db)?\s*(?:\(?a\)?)?\s*", text.lower())
        try:
            level = EquipmentIn.model_validate(
                {"name": machine.name, "noise_db": int(found[1]) if found else None}
            )
        except ValidationError:
            level = None
        if level is None or level.noise_db is None:
            raise ApiError(422, "not_a_noise", "Écrivez le niveau de bruit, par exemple 66 dB(A).")
        product = (
            self.db.get(CrmProduct, machine.crm_product_id)
            if machine.crm_product_id and has_module(self.org, "crm")
            else None
        )
        if product is None:
            change_item(self.db, self.org, self.user, machine, level)
            return
        product.noise_db = level.noise_db
        profile_sources.sync_product(self.db, product)
        audit(self.db, self.user.id, "update", "crm_product", product.id)

    # ---------- « Garder pour les prochains dossiers ? » ------------------------------------------

    def keep(self, key: str, keep: bool, person: PersonIn | None) -> None:
        said = self.board.answers.get(key)
        row = self.board.row(key)
        if said is None:
            raise ApiError(404, "unknown_row", "Répondez d'abord à cette question.")
        if keep and row.keep_in is None:
            raise ApiError(422, "not_kept", "Cette réponse ne vaut que pour ce dossier.")
        if keep and not said.kept:
            self._file(said, person)
        said.kept = keep
        self._done("keep", key)

    def _file(self, said: BidAnswer, person: PersonIn | None) -> None:
        key, value = said.key, said.value
        usual = promise_in(value) if key.startswith(PROMISE) else None
        line = key.removeprefix(LINE if key.startswith(LINE) else MARKER)
        if key in PEOPLE:
            self._person(key, value, person)
        elif key.startswith(COMMITMENT):
            commit_to(self.db, self.user, key.removeprefix(COMMITMENT), value)
        elif usual:
            commit_to(self.db, self.user, *usual)
        elif key.startswith(LINE):
            kept = [Said(line, value, keep=True)]
            document_answers.fill(self.db, self.org, self.user, self.bid, kept, self.storage)
        elif goes_to_profile(line):
            change = profile_change(line, value)
            if change is None:
                raise document_answers.unfiled(line, said.label)
            document_answers.file_in_profile(self.db, self.org, self.user, change)
        else:
            self._fact(said.label, value)

    def _person(self, role: str, value: str, person: PersonIn | None) -> None:
        """As the person checked it; without the form, nobody is named until they agree."""
        told = person_said(value)
        data = person or PersonIn(
            role="site_manager",
            name=told.name,
            job_title=told.job_title,
            years_total=told.years_total,
            years_company=told.years_company,
        )
        data = PersonIn.model_validate({**data.model_dump(), "role": role})
        rows = self.db.scalars(select(CompanyPerson).where(CompanyPerson.role == role))
        same = [p for p in rows if marker_key(p.name) == marker_key(data.name)]
        if same:
            change_item(self.db, self.org, self.user, same[0], data)
        else:
            add_item(self.db, self.org, self.user, CompanyPerson, data)

    def _fact(self, label: str, value: str) -> None:
        data = FactIn(kind="other", label=label[:1].upper() + label[1:], value=value)
        rows = self.db.scalars(select(CompanyFact).where(CompanyFact.kind == "other"))
        same = [f for f in rows if marker_key(f.label) == marker_key(label)]
        if same:
            change_item(self.db, self.org, self.user, same[0], data)
        else:
            add_item(self.db, self.org, self.user, CompanyFact, data)
