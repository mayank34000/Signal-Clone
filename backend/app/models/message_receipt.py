from __future__ import annotations

from datetime import datetime, timezone
from typing import TYPE_CHECKING

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base

if TYPE_CHECKING:
    from .message import Message
    from .user import User


class MessageReceipt(Base):
    __tablename__ = "message_receipts"
    __table_args__ = (
        UniqueConstraint(
            "message_id",
            "recipient_id",
            name="uq_message_receipts_message_recipient",
        ),
        CheckConstraint(
            "status IN ('sent', 'delivered', 'read')",
            name="ck_message_receipts_status",
        ),
        CheckConstraint(
            "(status = 'sent' AND delivered_at IS NULL AND read_at IS NULL) "
            "OR (status = 'delivered' AND delivered_at IS NOT NULL AND read_at IS NULL) "
            "OR (status = 'read' AND delivered_at IS NOT NULL AND read_at IS NOT NULL)",
            name="ck_message_receipts_status_timestamps",
        ),
        Index("ix_message_receipts_recipient_id", "recipient_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    message_id: Mapped[int] = mapped_column(ForeignKey("messages.id"), nullable=False)
    recipient_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="sent", nullable=False)
    sent_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )
    delivered_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    read_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    message: Mapped[Message] = relationship(
        "Message",
        back_populates="receipts",
        foreign_keys=[message_id],
    )
    recipient: Mapped[User] = relationship(
        "User",
        back_populates="message_receipts",
        foreign_keys=[recipient_id],
    )
