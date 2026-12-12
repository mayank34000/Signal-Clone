from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import aliased
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import get_current_user
from app.models.contact import Contact
from app.models.conversation import Conversation
from app.models.conversation_member import ConversationMember
from app.models.message import Message
from app.models.user import User
from app.schemas.conversations import (
    ConversationLastMessageResponse,
    ConversationMemberResponse,
    ConversationParticipantResponse,
    ConversationResponse,
    DirectConversationCreateRequest,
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


def get_latest_message_rows(db: Session, conversation_ids: list[int]) -> dict[int, dict]:
    if not conversation_ids:
        return {}
    ranked = select(
        Message.id.label("message_id"),
        func.row_number().over(
            partition_by=Message.conversation_id,
            order_by=(Message.created_at.desc(), Message.id.desc()),
        ).label("message_rank"),
    ).where(Message.conversation_id.in_(conversation_ids)).subquery()
    rows = db.execute(
        select(Message, User.display_name)
        .join(ranked, ranked.c.message_id == Message.id)
        .join(User, User.id == Message.sender_id)
        .where(ranked.c.message_rank == 1)
    ).all()
    return {
        message.conversation_id: {
            "id": str(message.id),
            "sender_id": str(message.sender_id),
            "sender_name": sender_name,
            "content": message.content,
            "message_type": message.message_type,
            "created_at": message.created_at,
            "deleted_at": message.deleted_at,
        }
        for message, sender_name in rows
    }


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
        left_at=membership.left_at,
        active=membership.left_at is None,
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
        description=conversation.description,
        avatar_url=conversation.avatar_url,
        created_by=conversation.creator_id,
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


def find_active_direct_conversation(
    db: Session,
    first_user_id: int,
    second_user_id: int,
) -> tuple[Conversation, list[tuple[ConversationMember, User]]] | None:
    first_membership = aliased(ConversationMember)
    second_membership = aliased(ConversationMember)
    candidates = db.scalars(
        select(Conversation)
        .join(
            first_membership,
            first_membership.conversation_id == Conversation.id,
        )
        .join(
            second_membership,
            second_membership.conversation_id == Conversation.id,
        )
        .where(
            Conversation.conversation_type == "direct",
            first_membership.user_id == first_user_id,
            first_membership.left_at.is_(None),
            second_membership.user_id == second_user_id,
            second_membership.left_at.is_(None),
        )
        .order_by(Conversation.updated_at.desc(), Conversation.id.desc())
    ).all()

    has_invalid_membership = False
    for conversation in candidates:
        members = get_active_member_rows(db, [conversation.id])
        member_ids = {user.id for _membership, user in members}
        if len(members) == 2 and member_ids == {first_user_id, second_user_id}:
            return conversation, members

        has_invalid_membership = True

    if has_invalid_membership:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An existing direct conversation has invalid membership",
        )

    return None


@router.post(
    "/direct",
    response_model=ConversationResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_or_get_direct_conversation(
    request: DirectConversationCreateRequest,
    response: Response,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ConversationResponse:
    current_user_id = current_user.id
    target_user = db.get(User, request.target_user_id)
    if target_user is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User not found",
        )

    if target_user.id == current_user_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="You cannot start a conversation with yourself",
        )

    contact_exists = db.scalar(
        select(Contact.id).where(
            Contact.owner_id == current_user_id,
            Contact.contact_user_id == target_user.id,
        )
    )
    if contact_exists is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Target user must be a contact",
        )

    low_user_id, high_user_id = sorted((current_user_id, target_user.id))

    try:
        keyed_conversation = db.scalar(
            select(Conversation).where(
                Conversation.conversation_type == "direct",
                Conversation.direct_user_low_id == low_user_id,
                Conversation.direct_user_high_id == high_user_id,
            )
        )

        if keyed_conversation is not None:
            members = get_active_member_rows(db, [keyed_conversation.id])
            member_ids = {user.id for _membership, user in members}
            if len(members) == 2 and member_ids == {low_user_id, high_user_id}:
                response.status_code = status.HTTP_200_OK
                return make_conversation_response(
                    keyed_conversation,
                    members,
                    current_user_id,
                )

            if low_user_id in member_ids and high_user_id in member_ids:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="An existing direct conversation has invalid membership",
                )

            # Release the unique pair key for a conversation with no active pair.
            keyed_conversation.direct_user_low_id = None
            keyed_conversation.direct_user_high_id = None
            db.flush()

        existing = find_active_direct_conversation(
            db,
            low_user_id,
            high_user_id,
        )
        if existing is not None:
            conversation, members = existing
            if (
                conversation.direct_user_low_id is None
                and conversation.direct_user_high_id is None
            ):
                conversation.direct_user_low_id = low_user_id
                conversation.direct_user_high_id = high_user_id
                db.flush()
                db.commit()

            response.status_code = status.HTTP_200_OK
            return make_conversation_response(
                conversation,
                members,
                current_user_id,
            )

        conversation = Conversation(
            conversation_type="direct",
            group_name=None,
            creator_id=current_user_id,
            direct_user_low_id=low_user_id,
            direct_user_high_id=high_user_id,
        )
        db.add(conversation)
        db.flush()

        owner_membership = ConversationMember(
            conversation_id=conversation.id,
            user_id=current_user_id,
            role="owner",
        )
        target_membership = ConversationMember(
            conversation_id=conversation.id,
            user_id=target_user.id,
            role="member",
        )
        db.add_all([owner_membership, target_membership])
        db.flush()

        payload = make_conversation_response(
            conversation,
            [
                (owner_membership, current_user),
                (target_membership, target_user),
            ],
            current_user_id,
        )
        db.commit()
        response.status_code = status.HTTP_201_CREATED
        return payload
    except IntegrityError:
        db.rollback()
        existing = find_active_direct_conversation(
            db,
            low_user_id,
            high_user_id,
        )
        if existing is not None:
            conversation, members = existing
            response.status_code = status.HTTP_200_OK
            return make_conversation_response(
                conversation,
                members,
                current_user_id,
            )

        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Unable to create direct conversation",
        ) from None
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to create direct conversation",
        ) from None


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

    latest_by_conversation = get_latest_message_rows(db, list(conversations_by_id))
    return [
        make_conversation_response(
            conversation,
            members_by_conversation.get(conversation.id, []),
            current_user.id,
        ).model_copy(update={
            "last_message": (
                ConversationLastMessageResponse(**latest_by_conversation[conversation.id])
                if conversation.id in latest_by_conversation else None
            ),
        })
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
