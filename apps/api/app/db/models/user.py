from datetime import datetime

from sqlalchemy import Boolean, CheckConstraint, DateTime, Text, true
from sqlalchemy.dialects.postgresql import CITEXT
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, IdMixin, OrgScoped, TimestampMixin


class User(IdMixin, TimestampMixin, OrgScoped, Base):
    __tablename__ = "users"
    __table_args__ = (CheckConstraint("role in ('org_admin','org_member')", name="role"),)

    email: Mapped[str] = mapped_column(CITEXT, unique=True, nullable=False)
    full_name: Mapped[str | None] = mapped_column(Text)
    role: Mapped[str] = mapped_column(Text, nullable=False, default="org_member")
    password_hash: Mapped[str | None] = mapped_column(Text)
    email_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    terms_accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    terms_version: Mapped[str | None] = mapped_column(Text)
    # The box « Voit les prix » (ADR-066): read `can_see_prices`, never this column alone.
    sees_prices: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=true()
    )

    @property
    def can_see_prices(self) -> bool:
        """An administrator always sees the prices, whatever the box says."""
        return self.role == "org_admin" or self.sees_prices
