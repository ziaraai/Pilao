"""What several tests of the assistant share (ADR-077): what the person says between two tools,
and a company registry that knows a few companies."""

import uuid

from sqlalchemy.orm import Session

from app.db.models import AssistantConversation, AssistantEntry
from app.integrations.recherche_entreprises import CompanyInfo, CompanyLookupUnavailable


def says(db: Session, talk_id: str, text: str = "oui") -> None:
    """The person answers in the conversation: only their own words let an e-mail go."""
    talk = db.get_one(AssistantConversation, uuid.UUID(talk_id))
    db.add(AssistantEntry(org_id=talk.org_id, conversation_id=talk.id, kind="user", text=text))
    db.commit()


class Registry:
    """The national registry, with the companies a test gives it."""

    def __init__(self, *known: CompanyInfo) -> None:
        self.known = list(known)
        self.down = False
        self.asked: list[str] = []

    def _up(self, asked: str) -> None:
        self.asked.append(asked)
        if self.down:
            raise CompanyLookupUnavailable("down")

    def lookup_siret(self, siret: str) -> CompanyInfo | None:
        self._up(siret)
        return next((c for c in self.known if c.siret == siret), None)

    def search_companies(self, q: str, limit: int = 5) -> list[CompanyInfo]:
        self._up(q)
        return self.known[:limit]


def company(name: str, siret: str, city: str = "LYON", **more: object) -> CompanyInfo:
    given: dict[str, object] = {
        "siren": siret[:9],
        "siret": siret,
        "name": name,
        "legal_form": "5710",
        "address_line": "12 RUE DES LILAS",
        "postal_code": "69003",
        "city": city,
        "is_active": True,
        **more,
    }
    return CompanyInfo(**given)  # type: ignore[arg-type]
