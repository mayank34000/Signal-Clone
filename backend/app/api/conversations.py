from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import get_current_user
from app.models.conversation import Conversation
from app.models.conversation_member import ConversationMember
from app.models.user import User
from app.schemas.conversations import (
    ConversationMemberResponse,
    ConversationParticipantResponse,
    ConversationResponse,
)


router = APIRouter(prefix="/api/conversations", tags=["conversations"])


def get_active_member_rows(
    db: Session,
    conversation_ids: list[int],
) -> list[tuple[ConversationMember, User]]:
    if not conversation_ids:
        return []

    return db.execute(
        select(ConversationMember, User)
        .join(User, ConversationMember.user_id == User.id)
        .where(
            ConversationMember.conversation_id.in_(conversation_ids),
            ConversationMember.left_at.is_(None),
        )
        .order_by(
            ConversationMember.conversation_id,
            ConversationMember.joined_at,
            User.id,
        )
    ).all()


def make_member_response(
    membership: ConversationMember,
    user: User,
) -> ConversationMemberResponse:
    return ConversationMemberResponse(
        user_id=user.id,
        username=user.username,
        display_name=user.display_name,
        avatar_url=user.avatar_url,
        role=membership.role,
        joined_at=membership.joined_at,
    )


def make_conversation_response(
    conversation: Conversation,
    members: list[tuple[ConversationMember, User]],
    current_user_id: int,
) -> ConversationResponse:
    other_participant = next(
        (
            ConversationParticipantResponse(
                user_id=user.id,
                username=user.username,
                display_name=user.display_name,
                avatar_url=user.avatar_url,
            )
            for _membership, user in members
            if user.id != current_user_id
        ),
        None,
    )

    return ConversationResponse(
        id=conversation.id,
        conversation_type=conversation.conversation_type,
        group_name=conversation.group_name,
        created_at=conversation.created_at,
        updated_at=conversation.updated_at,
        member_count=len(members),
        other_participant=(
            other_participant
            if conversation.conversation_type == "direct"
            else None
        ),
    )


def get_active_conversation(
    db: Session,
    conversation_id: int,
    current_user_id: int,
) -> Conversation | None:
    return db.scalar(
        select(Conversation)
        .join(
            ConversationMember,
            ConversationMember.conversation_id == Conversation.id,
        )
        .where(
            Conversation.id == conversation_id,
            ConversationMember.user_id == current_user_id,
            ConversationMember.left_at.is_(None),
        )
    )


@router.get("", response_model=list[ConversationResponse])
def list_conversations(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[ConversationResponse]:
    conversations = db.scalars(
        select(Conversation)
        .join(
            ConversationMember,
            ConversationMember.conversation_id == Conversation.id,
        )
        .where(
            ConversationMember.user_id == current_user.id,
            ConversationMember.left_at.is_(None),
        )
        .order_by(Conversation.updated_at.desc(), Conversation.id.desc())
    ).all()

    conversations_by_id = {conversation.id: conversation for conversation in conversations}
    member_rows = get_active_member_rows(db, list(conversations_by_id))
    members_by_conversation: dict[int, list[tuple[ConversationMember, User]]] = {}
    for membership, user in member_rows:
        members_by_conversation.setdefault(membership.conversation_id, []).append(
            (membership, user)
        )

    return [
        make_conversation_response(
            conversation,
            members_by_conversation.get(conversation.id, []),
            current_user.id,
        )
        for conversation in conversations_by_id.values()
    ]


@router.get("/{conversation_id}", response_model=ConversationResponse)
def get_conversation_details(
    conversation_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ConversationResponse:
    conversation = get_active_conversation(db, conversation_id, current_user.id)
    if conversation is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Conversation not found",
        )

    members = get_active_member_rows(db, [conversation.id])
    return make_conversation_response(conversation, members, current_user.id)


@router.get(
    "/{conversation_id}/members",
    response_model=list[ConversationMemberResponse],
)
def list_conversation_members(
    conversation_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[ConversationMemberResponse]:
    conversation = get_active_conversation(db, conversation_id, current_user.id)
    if conversation is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Conversation not found",
        )

    return [
        make_member_response(membership, user)
        for membership, user in get_active_member_rows(db, [conversation.id])
    ]
