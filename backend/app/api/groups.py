from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import get_current_user
from app.core.realtime import provider_name, publish_event, publish_user_event, revoke_ably_client_tokens
from app.models.contact import Contact
from app.models.conversation import Conversation
from app.models.conversation_member import ConversationMember
from app.models.user import User
from app.schemas.groups import (
    GroupAddMemberRequest,
    GroupCreateRequest,
    GroupMemberResponse,
    GroupPatchRequest,
    GroupResponse,
    GroupRoleRequest,
)


router = APIRouter(prefix="/api/groups", tags=["groups"])
MAX_GROUP_MEMBERS = 100


def _active_group(db: Session, group_id: int, user_id: int, *, lock: bool = False) -> Conversation:
    query = (
        select(Conversation)
        .join(ConversationMember, ConversationMember.conversation_id == Conversation.id)
        .where(
            Conversation.id == group_id,
            Conversation.conversation_type == "group",
            ConversationMember.user_id == user_id,
            ConversationMember.left_at.is_(None),
        )
    )
    if lock:
        query = query.with_for_update()
    group = db.scalar(query)
    if group is None:
        raise HTTPException(status_code=404, detail="Group not found")
    return group


def _admin_membership(db: Session, group_id: int, user_id: int) -> ConversationMember:
    membership = db.scalar(select(ConversationMember).where(
        ConversationMember.conversation_id == group_id,
        ConversationMember.user_id == user_id,
        ConversationMember.left_at.is_(None),
    ))
    if membership is None:
        raise HTTPException(status_code=404, detail="Group not found")
    if membership.role != "admin":
        raise HTTPException(status_code=403, detail="Group administrator access required")
    return membership


def _member_rows(db: Session, group_id: int) -> list[tuple[ConversationMember, User]]:
    return db.execute(
        select(ConversationMember, User)
        .join(User, User.id == ConversationMember.user_id)
        .where(
            ConversationMember.conversation_id == group_id,
            ConversationMember.left_at.is_(None),
        )
        .order_by(ConversationMember.joined_at, User.id)
    ).all()


def _member_response(membership: ConversationMember, user: User) -> GroupMemberResponse:
    return GroupMemberResponse(
        user_id=user.id,
        username=user.username,
        display_name=user.display_name,
        avatar_url=user.avatar_url,
        role=membership.role,
        joined_at=membership.joined_at,
        left_at=membership.left_at,
        active=membership.left_at is None,
    )


def _group_response(db: Session, group: Conversation) -> GroupResponse:
    members = [_member_response(membership, user) for membership, user in _member_rows(db, group.id)]
    return GroupResponse(
        id=group.id,
        name=group.group_name or "Unnamed group",
        description=group.description,
        avatar_url=group.avatar_url,
        created_by=group.creator_id,
        created_at=group.created_at,
        updated_at=group.updated_at,
        member_count=len(members),
        members=members,
    )


def _require_contacts(db: Session, owner_id: int, user_ids: set[int]) -> None:
    if not user_ids:
        return
    allowed = set(db.scalars(select(Contact.contact_user_id).where(
        Contact.owner_id == owner_id,
        Contact.contact_user_id.in_(user_ids),
    )).all())
    if allowed != user_ids:
        raise HTTPException(status_code=403, detail="All group participants must be your contacts")


async def _membership_updated(group_id: int, action: str, user_id: int) -> None:
    await publish_event(group_id, {
        "type": "conversation:members_updated",
        "data": {"conversation_id": str(group_id), "action": action, "user_id": str(user_id)},
    })


@router.post("", response_model=GroupResponse, status_code=status.HTTP_201_CREATED)
async def create_group(
    request: GroupCreateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> GroupResponse:
    if len(request.member_ids) != len(set(request.member_ids)):
        raise HTTPException(status_code=422, detail="Duplicate group members are not allowed")
    if current_user.id in request.member_ids:
        raise HTTPException(status_code=422, detail="Do not include yourself in member_ids")
    member_ids = set(request.member_ids)
    if len(member_ids) + 1 > MAX_GROUP_MEMBERS:
        raise HTTPException(status_code=422, detail=f"Groups are limited to {MAX_GROUP_MEMBERS} members")
    users = db.scalars(select(User).where(User.id.in_(member_ids))).all()
    if {user.id for user in users} != member_ids:
        raise HTTPException(status_code=404, detail="One or more users were not found")
    _require_contacts(db, current_user.id, member_ids)

    group = Conversation(
        conversation_type="group",
        group_name=request.name,
        description=request.description,
        avatar_url=request.avatar_url,
        creator_id=current_user.id,
    )
    try:
        db.add(group)
        db.flush()
        db.add(ConversationMember(conversation_id=group.id, user_id=current_user.id, role="admin"))
        db.add_all(ConversationMember(conversation_id=group.id, user_id=user_id, role="member") for user_id in sorted(member_ids))
        db.commit()
        db.refresh(group)
    except (IntegrityError, SQLAlchemyError):
        db.rollback()
        raise HTTPException(status_code=500, detail="Unable to create group") from None
    result = _group_response(db, group)
    for user_id in member_ids:
        await publish_user_event(user_id, {"type": "conversation:added", "data": {"conversation_id": str(group.id)}})
    return result


@router.get("/{group_id}", response_model=GroupResponse)
def get_group(
    group_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> GroupResponse:
    group = _active_group(db, group_id, current_user.id)
    return _group_response(db, group)


@router.patch("/{group_id}", response_model=GroupResponse)
async def patch_group(
    group_id: int,
    request: GroupPatchRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> GroupResponse:
    group = _active_group(db, group_id, current_user.id, lock=True)
    _admin_membership(db, group_id, current_user.id)
    values = request.model_dump(exclude_unset=True)
    if not values:
        raise HTTPException(status_code=422, detail="No group metadata supplied")
    for field, value in values.items():
        setattr(group, "group_name" if field == "name" else field, value)
    group.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(group)
    await publish_event(group_id, {"type": "conversation:group_updated", "data": {"conversation_id": str(group_id)}})
    return _group_response(db, group)


@router.get("/{group_id}/members", response_model=list[GroupMemberResponse])
def list_group_members(
    group_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[GroupMemberResponse]:
    _active_group(db, group_id, current_user.id)
    return [_member_response(membership, user) for membership, user in _member_rows(db, group_id)]


@router.post("/{group_id}/members", response_model=GroupMemberResponse, status_code=status.HTTP_201_CREATED)
async def add_group_member(
    group_id: int,
    request: GroupAddMemberRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> GroupMemberResponse:
    group = _active_group(db, group_id, current_user.id, lock=True)
    _admin_membership(db, group_id, current_user.id)
    if request.user_id == current_user.id:
        raise HTTPException(status_code=409, detail="You are already a group member")
    user = db.get(User, request.user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="User not found")
    _require_contacts(db, current_user.id, {user.id})
    active_count = db.scalar(select(func.count()).select_from(ConversationMember).where(
        ConversationMember.conversation_id == group_id,
        ConversationMember.left_at.is_(None),
    )) or 0
    if active_count >= MAX_GROUP_MEMBERS:
        raise HTTPException(status_code=409, detail=f"Groups are limited to {MAX_GROUP_MEMBERS} members")
    membership = db.scalar(select(ConversationMember).where(
        ConversationMember.conversation_id == group_id,
        ConversationMember.user_id == user.id,
    ))
    if membership is not None and membership.left_at is None:
        raise HTTPException(status_code=409, detail="User is already a group member")
    if membership is None:
        membership = ConversationMember(conversation_id=group_id, user_id=user.id, role="member")
        db.add(membership)
    else:
        membership.role = "member"
        membership.joined_at = datetime.now(timezone.utc)
        membership.left_at = None
    group.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(membership)
    await _membership_updated(group_id, "added", user.id)
    await publish_user_event(user.id, {"type": "conversation:added", "data": {"conversation_id": str(group_id)}})
    return _member_response(membership, user)


@router.delete("/{group_id}/members/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_group_member(
    group_id: int,
    user_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> None:
    group = _active_group(db, group_id, current_user.id, lock=True)
    actor = db.scalar(select(ConversationMember).where(
        ConversationMember.conversation_id == group_id,
        ConversationMember.user_id == current_user.id,
        ConversationMember.left_at.is_(None),
    ))
    if actor is None:
        raise HTTPException(status_code=404, detail="Group not found")
    if user_id != current_user.id and actor.role != "admin":
        raise HTTPException(status_code=403, detail="Group administrator access required")
    target = db.scalar(select(ConversationMember).where(
        ConversationMember.conversation_id == group_id,
        ConversationMember.user_id == user_id,
        ConversationMember.left_at.is_(None),
    ))
    if target is None:
        raise HTTPException(status_code=404, detail="Group member not found")
    if user_id != current_user.id and target.role == "admin" and current_user.id != group.creator_id:
        raise HTTPException(status_code=403, detail="Only the group creator can remove another administrator")
    if target.role == "admin":
        admin_count = db.scalar(select(func.count()).select_from(ConversationMember).where(
            ConversationMember.conversation_id == group_id,
            ConversationMember.role == "admin",
            ConversationMember.left_at.is_(None),
        )) or 0
        if admin_count <= 1:
            raise HTTPException(status_code=409, detail="Transfer administrator role before leaving or removing the last administrator")
    target.left_at = datetime.now(timezone.utc)
    group.updated_at = datetime.now(timezone.utc)
    db.commit()
    if provider_name() == "local":
        from app.api.messages import manager

        await manager.disconnect_member(group_id, user_id)
    elif provider_name() == "ably":
        await publish_user_event(user_id, {"type": "conversation:removed", "data": {"conversation_id": str(group_id)}})
        try:
            await revoke_ably_client_tokens(user_id)
        except RuntimeError:
            raise HTTPException(status_code=503, detail="Member was removed, but realtime token revocation failed") from None
    await _membership_updated(group_id, "removed", user_id)


@router.patch("/{group_id}/members/{user_id}/role", response_model=GroupMemberResponse)
async def update_group_member_role(
    group_id: int,
    user_id: int,
    request: GroupRoleRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> GroupMemberResponse:
    group = _active_group(db, group_id, current_user.id, lock=True)
    _admin_membership(db, group_id, current_user.id)
    target = db.scalar(select(ConversationMember).where(
        ConversationMember.conversation_id == group_id,
        ConversationMember.user_id == user_id,
        ConversationMember.left_at.is_(None),
    ))
    if target is None:
        raise HTTPException(status_code=404, detail="Group member not found")
    if target.role == "admin" and request.role != "admin":
        admin_count = db.scalar(select(func.count()).select_from(ConversationMember).where(
            ConversationMember.conversation_id == group_id,
            ConversationMember.role == "admin",
            ConversationMember.left_at.is_(None),
        )) or 0
        if admin_count <= 1:
            raise HTTPException(status_code=409, detail="A group must keep at least one administrator")
        if user_id != current_user.id and current_user.id != group.creator_id:
            raise HTTPException(status_code=403, detail="Only the group creator can demote another administrator")
        if user_id == group.creator_id and current_user.id != group.creator_id:
            raise HTTPException(status_code=403, detail="Only the group creator can change their administrator role")
    target.role = request.role
    group.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(target)
    await _membership_updated(group_id, "role_changed", user_id)
    return _member_response(target, target.user)

