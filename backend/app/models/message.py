from __future__ import annotations

from datetime import datetime, timezone
from typing import TYPE_CHECKING

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, JSON, Text, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base

if TYPE_CHECKING:
    from .conversation import Conversation
    from .message_receipt import MessageReceipt
    from .reaction import Reaction
    from .user import User


class Message(Base):
    __tablename__ = "messages"
    __table_args__ = (
        CheckConstraint(
            "message_type IN ('text', 'attachment')",
            name="ck_messages_type",
        ),
        CheckConstraint(
            "message_type != 'text' OR (content IS NOT NULL AND length(content) > 0)",
            name="ck_text_messages_have_content",
        ),
        Index("ix_messages_conversation_created_at", "conversation_id", "created_at"),
        Index("ix_messages_sender_id", "sender_id"),
        UniqueConstraint(
            "conversation_id", "sender_id", "client_message_id",
            name="uq_messages_client_idempotency",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    conversation_id: Mapped[int] = mapped_column(
        ForeignKey("conversations.id"),
        nullable=False,
    )
    sender_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)
    content: Mapped[str | None] = mapped_column(Text, nullable=True)
    reply_to_message_id: Mapped[int | None] = mapped_column(
        ForeignKey("messages.id", ondelete="SET NULL"), nullable=True,
    )
    link_preview: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    edit_count: Mapped[int] = mapped_column(default=0, nullable=False)
    reaction_version: Mapped[int] = mapped_column(default=0, server_default="0", nullable=False)
    client_message_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    message_type: Mapped[str] = mapped_column(
        String(20),
        default="text",
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )
    edited_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    deleted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    conversation: Mapped[Conversation] = relationship(
        "Conversation",
        back_populates="messages",
        foreign_keys=[conversation_id],
    )
    sender: Mapped[User] = relationship(
        "User",
        back_populates="sent_messages",
        foreign_keys=[sender_id],
    )
    receipts: Mapped[list[MessageReceipt]] = relationship(
        "MessageReceipt",
        back_populates="message",
        foreign_keys="MessageReceipt.message_id",
    )
    reactions: Mapped[list[Reaction]] = relationship(
        "Reaction",
        back_populates="message",
        foreign_keys="Reaction.message_id",
    )
