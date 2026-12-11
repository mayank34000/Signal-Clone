from __future__ import annotations

from datetime import datetime, timezone
from typing import TYPE_CHECKING

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base

if TYPE_CHECKING:
    from .user import User


class Contact(Base):
    __tablename__ = "contacts"
    __table_args__ = (
        UniqueConstraint(
            "owner_id",
            "contact_user_id",
            name="uq_contacts_owner_contact_user",
        ),
        CheckConstraint(
            "owner_id != contact_user_id",
            name="ck_contacts_no_self_contact",
        ),
        Index("ix_contacts_contact_user_id", "contact_user_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)
    contact_user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id"),
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    owner: Mapped[User] = relationship(
        "User",
        back_populates="contacts",
        foreign_keys=[owner_id],
    )
    contact_user: Mapped[User] = relationship(
        "User",
        back_populates="added_as_contact",
        foreign_keys=[contact_user_id],
    )
