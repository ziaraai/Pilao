"""What the company joins about its people and what it cleans with (US-1.8, ADR-099): the CVs,
the trainings of the vault, the sheets of the products and machines. They leave in the ZIP only
when the RC asks for them; a CV only with the agreement of its person."""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.lookup import by_id
from app.db.models import (
    Bid,
    CompanyPerson,
    CompanyProduct,
    ComplianceDocument,
    Equipment,
    File,
    Organization,
)
from app.domain.required_pieces import Part, parts_of
from app.domain.vault import PERSON
from app.exports.dc_forms import proof_label
from app.services.documents import latest_analysis
from app.services.vault import usable_documents

FOLDERS: dict[Part, str] = {
    "cv": "CV",
    "trainings": "Attestations du personnel",
    "sheets": "Fiches techniques et de sécurité",
}


@dataclass(frozen=True)
class Paper:
    title: str
    file_id: uuid.UUID
    until: date | None = None


def cvs(db: Session) -> tuple[list[Paper], int]:
    """The CVs that may leave, and how many wait for the agreement of their person."""
    people = db.scalars(
        select(CompanyPerson)
        .where(CompanyPerson.cv_file_id.is_not(None))
        .order_by(CompanyPerson.created_at)
    ).all()
    ready = [Paper(f"CV - {p.name}", p.cv_file_id) for p in people if p.agreed and p.cv_file_id]
    return ready, len(people) - len(ready)


def certificates(db: Session, org: Organization, today: date) -> list[ComplianceDocument]:
    """The trainings of the people: confirmed and in date only."""
    return [d for d in usable_documents(db, org, today) if d.kind == PERSON]


def sheets(db: Session) -> list[Paper]:
    """The sheets of the products, then those of the machines, each file once."""
    products = db.scalars(select(CompanyProduct).order_by(CompanyProduct.created_at))
    machines = db.scalars(select(Equipment).order_by(Equipment.created_at))
    found = [(p.name, p.sheet_file_id) for p in products]
    found += [(m.name, m.spec_file_id) for m in machines]
    papers = {file_id: Paper(name, file_id) for name, file_id in found if file_id is not None}
    return list(papers.values())


def papers(db: Session, org: Organization, part: Part, today: date) -> list[Paper]:
    if part == "cv":
        return cvs(db)[0]
    if part == "trainings":
        return [
            Paper(proof_label(d), d.file_id, d.valid_until) for d in certificates(db, org, today)
        ]
    return sheets(db) if part == "sheets" else []


def asked(db: Session, bid: Bid) -> set[Part]:
    """What the RC asks to join, from the last analysis; nothing before it."""
    analysis = latest_analysis(db, bid)
    required = ((analysis.data if analysis else None) or {}).get("required_documents", [])
    return {part for d in required for part in parts_of(d["name"], d.get("compliance_kind"))}


def named_files(db: Session, found: Sequence[Paper]) -> list[tuple[str, File]]:
    """« CV - Ana Silva.pdf »."""
    records = by_id(db, File, [p.file_id for p in found])
    return [
        (f"{p.title}.{record.filename.rsplit('.', 1)[-1]}", record)
        for p in found
        if (record := records.get(p.file_id)) is not None
    ]
