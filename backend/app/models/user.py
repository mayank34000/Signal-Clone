from __future__ import annotations

from datetime import datetime, timezone
from typing import TYPE_CHECKING

from sqlalchemy import DateTime, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base

if TYPE_CHECKING:
    from .contact import Contact
    from .conversation import Conversation
    from .conversation_member import ConversationMember
    from .message import Message
    from .message_receipt import MessageReceipt
    from .reaction import Reaction


class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        UniqueConstraint("username", name="uq_users_username"),
        UniqueConstraint("phone_number", name="uq_users_phone_number"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(50), nullable=False)
    phone_number: Mapped[str | None] = mapped_column(String(20), nullable=True)
    display_name: Mapped[str] = mapped_column(String(100), nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    avatar_url: Mapped[str | None] = mapped_column(String(2048), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    contacts: Mapped[list[Contact]] = relationship(
        "Contact",
        back_populates="owner",
        foreign_keys="Contact.owner_id",
    )
    added_as_contact: Mapped[list[Contact]] = relationship(
        "Contact",
        back_populates="contact_user",
        foreign_keys="Contact.contact_user_id",
    )
    created_conversations: Mapped[list[Conversation]] = relationship(
        "Conversation",
        back_populates="creator",
        foreign_keys="Conversation.creator_id",
    )
    conversation_memberships: Mapped[list[ConversationMember]] = relationship(
        "ConversationMember",
        back_populates="user",
        foreign_keys="ConversationMember.user_id",
    )
    sent_messages: Mapped[list[Message]] = relationship(
        "Message",
        back_populates="sender",
        foreign_keys="Message.sender_id",
    )
    message_receipts: Mapped[list[MessageReceipt]] = relationship(
        "MessageReceipt",
        back_populates="recipient",
        foreign_keys="MessageReceipt.recipient_id",
    )
    reactions: Mapped[list[Reaction]] = relationship(
        "Reaction",
        back_populates="user",
        foreign_keys="Reaction.user_id",
    )
