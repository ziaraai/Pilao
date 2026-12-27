"""The state of each piece the RC asks for (ADR-098): what Pilao filled, what it still asks, what
the company joins or signs. Read again at each visit: the profile, the vault, the price file and
the clock all move."""

import uuid
from dataclasses import dataclass
from functools import cached_property

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Bid, DceFile, GeneratedDocument, Organization, PriceSheet
from app.domain.go_no_go import DocumentCheck
from app.domain.memoir_checks import marker_key
from app.domain.required_pieces import Part, State, buyer_file, parts_of, worst
from app.domain.vault import paris_today
from app.exports.dc_forms import FORMS
from app.services import (
    commitment,
    dce_analysis,
    document_answers,
    exports,
    joined_papers,
    missing,
    pricing,
)
from app.services.documents import latest_analysis

SIGNING = marker_key("lieu et date de signature")  # never asked: it is said by hand, signing
PRICES: tuple[Part, ...] = ("bpu", "dpgf", "dqe", "prices")

# What is always up to the company, and why
_THEIRS: dict[Part, tuple[State, str, str]] = {
    "dume": (
        "hand",
        "DUME",
        "Il se remplit en ligne. Si le règlement l'accepte, donnez DC1 et DC2 à la place.",
    ),
    "dc4": ("maybe", "DC4", "Seulement si vous sous-traitez : un DC4 par sous-traitant."),
    "visit": ("join", "Attestation de visite", "L'acheteur la signe le jour de la visite."),
    "bank": (
        "join",
        "RIB",
        "Pilao n'écrit jamais vos coordonnées bancaires : joignez-le vous-même.",
    ),
    "power": (
        "maybe",
        "Pouvoir",
        "Seulement si la personne qui signe n'est pas le représentant légal.",
    ),
    "receivership": (
        "maybe",
        "Copie du jugement",
        "Seulement si l'entreprise est en redressement judiciaire.",
    ),
    "rules": (
        "maybe",
        "Document de l'acheteur",
        "À joindre seulement si le règlement le demande signé.",
    ),
}
NO_ACT = (
    "Le DCE n'en contient pas : l'acheteur le fait souvent signer après son choix. Vérifiez le "
    "règlement."
)
NO_PRICES = "Le DCE n'a pas de fichier de prix : joignez votre offre de prix."
BY_ANOTHER = "Il se remplit avec un compte qui voit les prix."
BY_HAND = "Un modèle de l'acheteur, que Pilao ne remplit pas : ouvrez-le et remplissez-le."
_NOT_GIVEN: dict[Part, str] = {
    "cv": "Ajoutez les CV à votre encadrement, dans le profil : Pilao les joindra.",
    "trainings": "Déposez les attestations de vos agents dans le coffre-fort : Pilao les joindra.",
    "sheets": "Ajoutez les fiches à vos produits, dans le profil ou le stock : Pilao les joindra.",
}
_VAULT: dict[str, State] = {"available": "ready", "missing": "join"}  # else: to check
_TO_SIGN: dict[str, str] = {
    "commitment": "Il vous reste à le relire, à le dater et à le signer.",
    "dc1": "Il vous reste à cocher la déclaration sur l'honneur, à dater et à signer.",
    "dc2": "Il vous reste à dater et à signer.",
}


@dataclass(frozen=True)
class PartState:
    part: Part
    label: str
    state: State
    count: int | None = None
    detail: str | None = None
    kind: str | None = None
    dce_file_id: uuid.UUID | None = None
    file_id: uuid.UUID | None = None


@dataclass(frozen=True)
class Piece:
    name: str
    phase: str
    parts: list[PartState]

    @property
    def state(self) -> State:
        return worst(p.state for p in self.parts)


def _left(doc: GeneratedDocument, sees_prices: bool) -> int:
    lines = document_answers.shown_lines(doc, sees_prices)
    return sum(line.value is None and line.key != SIGNING for line in lines)


class _Reader:
    """Each part of a list of pieces; what several of them need is read once."""

    def __init__(self, db: Session, org: Organization, bid: Bid, sees_prices: bool) -> None:
        self.db, self.org, self.bid, self.sees_prices = db, org, bid, sees_prices

    def of(self, part: Part, name: str, check: DocumentCheck) -> list[PartState]:
        if part in FORMS:
            return [self._form(part)]
        if part == "commitment":
            return self._acts
        if part in PRICES:
            return self._price_files(part)
        if part == "memoir":
            return [self._memoir]
        if part in joined_papers.FOLDERS:
            return [self._joined(part)]
        if part == "vault":
            return [PartState(part, name, _VAULT.get(check.status, "check"), detail=check.detail)]
        return [self._theirs(part, name)]

    @cached_property
    def _forms(self) -> dict[str, GeneratedDocument]:
        return missing.latest_documents(self.db, self.bid)

    @cached_property
    def _files(self) -> dict[str, DceFile]:
        return {f.path: f for f in commitment.current_files(self.db, self.bid)}

    def _form(self, part: Part) -> PartState:
        label = FORMS[part][0].split(" — ")[0]
        doc = self._forms.get(part)
        if doc is None:
            return PartState(part, label, "fill", kind=part)
        left, sign = _left(doc, self.sees_prices), _TO_SIGN.get(part)
        state: State = "complete" if left else "sign" if sign else "ready"
        return PartState(part, label, state, left or None, sign, part, None, doc.file_id)

    @cached_property
    def _acts(self) -> list[PartState]:
        acts = [
            a
            for a in commitment.acts_of(self.db, self.bid)
            if not commitment.other_lot(self.bid, a)
        ]
        made = commitment.made(self.db, self.bid, acts)
        if not acts:
            return [PartState("commitment", commitment.LABEL, "join", detail=NO_ACT)]
        if not made and len(acts) > 1:
            detail = f"Le DCE en a {len(acts)} : remplissez celui de votre lot."
            return [
                PartState(
                    "commitment", commitment.LABEL, "fill", detail=detail, kind=commitment.KIND
                )
            ]
        return [self._act(a, made.get(a.id)) for a in acts if a.id in made or not made]

    def _act(self, act: DceFile, doc: GeneratedDocument | None) -> PartState:
        label = act.path.rsplit("/", 1)[-1]

        def said(
            state: State, count: int | None, detail: str | None, file_id: uuid.UUID | None
        ) -> PartState:
            kind = commitment.KIND
            return PartState("commitment", label, state, count, detail, kind, act.id, file_id)

        if doc is None:
            return said("fill", None, None, act.file_id)
        seen = self.sees_prices or not doc.priced
        file_id = doc.file_id if seen else None
        amount = commitment.amount_of(self.db, self.bid, act, doc) if self.sees_prices else None
        left = _left(doc, self.sees_prices)
        if amount is not None and amount.state == "gap":
            return said("check", left or None, amount.note, file_id)
        if left:
            return said("complete", left, None, file_id)
        return said("sign", None, _TO_SIGN["commitment"], file_id)

    @cached_property
    def _priced(self) -> list[tuple[DceFile, PartState]]:
        files = pricing.shown_price_files(self.db, self.bid)
        sheets = {
            sheet.dce_file_id: sheet
            for sheet in self.db.scalars(
                select(PriceSheet).where(
                    PriceSheet.dce_file_id.in_([f.id for f in files]), PriceSheet.status == "ready"
                )
            )
        }
        rates = pricing.rates_of(self.db, self.bid.org_id) if sheets else None
        out = []
        for f in files:
            sheet = sheets.get(f.id)
            left = pricing.priced_sheet(self.db, sheet, rates)[1].missing_count if sheet else 0
            state: State = "fill" if sheet is None else "complete" if left else "ready"
            detail = None if self.sees_prices or state == "ready" else BY_ANOTHER
            label = f.path.rsplit("/", 1)[-1]
            out.append((f, PartState("prices", label, state, left or None, detail)))
        return out

    def _price_files(self, part: Part) -> list[PartState]:
        own = [state for f, state in self._priced if f.detected_kind == part]
        found = own or [state for _, state in self._priced]
        return found or [PartState("prices", "Prix", "join", detail=NO_PRICES)]

    @cached_property
    def _memoir(self) -> PartState:
        label, memoir = "Mémoire technique", missing.latest_memoir(self.db, self.bid)
        if memoir is None or memoir.status == "draft":
            return PartState("memoir", label, "fill")
        if memoir.status == "generating":
            return PartState("memoir", label, "wait", detail="Pilao le rédige.")
        check = exports.export_check(self.db, memoir)
        left = sum(len(items) for _, items in check.to_complete)
        if check.not_drafted:
            names = ", ".join(check.not_drafted)
            return PartState("memoir", label, "complete", left or None, f"À rédiger : {names}.")
        if left:
            return PartState("memoir", label, "complete", left)
        return PartState("memoir", label, "ready", detail="Relisez-le avant de l'envoyer.")

    def _joined(self, part: Part) -> PartState:
        """The CVs, the trainings, the sheets: they leave in the ZIP by themselves."""
        name = joined_papers.FOLDERS[part]
        found = joined_papers.papers(self.db, self.org, part, paris_today())
        limit = self.bid.deadline_at.date() if self.bid.deadline_at else None
        late = [p for p in found if limit and p.until and p.until < limit]
        waiting = joined_papers.cvs(self.db)[1] if part == "cv" else 0
        if late:
            said = f"{late[0].title} expire avant la date limite."
            return PartState(part, name, "check", len(late), said)
        if waiting:
            said = "Notez l'accord de la personne dans votre profil : son CV partira dans le ZIP."
            return PartState(part, name, "complete", waiting, said)
        if not found:
            return PartState(part, name, "join", detail=_NOT_GIVEN[part])
        one = "1 document part" if len(found) == 1 else f"{len(found)} documents partent"
        return PartState(part, name, "ready", detail=f"{one} dans le ZIP.")

    def _theirs(self, part: Part, name: str) -> PartState:
        path = buyer_file(name, self._files)
        given = self._files[path].file_id if path else None
        if part in _THEIRS:
            state, label, detail = _THEIRS[part]
            return PartState(part, label, state, detail=detail, file_id=given)
        if path is None:
            return PartState(part, name, "join")
        label = path.rsplit("/", 1)[-1]
        return PartState(part, label, "hand", detail=BY_HAND, file_id=given)


def pieces_of(db: Session, org: Organization, bid: Bid, sees_prices: bool) -> list[Piece]:
    """In the order of the analysis; none before it."""
    analysis = latest_analysis(db, bid)
    data = (analysis.data if analysis else None) or {}
    if not data.get("required_documents"):
        return []
    reader = _Reader(db, org, bid, sees_prices)
    return [
        Piece(c.name, c.phase, [p for part in parts for p in reader.of(part, c.name, c)])
        for c in dce_analysis.review(db, org, bid, data)[0]
        if (parts := parts_of(c.name, c.compliance_kind))
    ]
