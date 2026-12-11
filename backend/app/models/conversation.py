from __future__ import annotations

from datetime import datetime, timezone
from typing import TYPE_CHECKING

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base

if TYPE_CHECKING:
    from .conversation_member import ConversationMember
    from .message import Message
    from .user import User


class Conversation(Base):
    __tablename__ = "conversations"
    __table_args__ = (
        CheckConstraint(
            "conversation_type IN ('direct', 'group')",
            name="ck_conversations_type",
        ),
        CheckConstraint(
            "conversation_type != 'direct' OR group_name IS NULL",
            name="ck_direct_conversations_have_no_group_name",
        ),
        Index("ix_conversations_creator_id", "creator_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    conversation_type: Mapped[str] = mapped_column(String(20), nullable=False)
    group_name: Mapped[str | None] = mapped_column(String(100), nullable=True)
    creator_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    creator: Mapped[User] = relationship(
        "User",
        back_populates="created_conversations",
        foreign_keys=[creator_id],
    )
    members: Mapped[list[ConversationMember]] = relationship(
        "ConversationMember",
        back_populates="conversation",
        foreign_keys="ConversationMember.conversation_id",
    )
    messages: Mapped[list[Message]] = relationship(
        "Message",
        back_populates="conversation",
        foreign_keys="Message.conversation_id",
    )
