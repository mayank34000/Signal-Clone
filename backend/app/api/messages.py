from __future__ import annotations

import json
import logging
import os
import time
import asyncio
from datetime import datetime, timedelta, timezone

import jwt
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, WebSocket, WebSocketDisconnect, status
from pydantic import BaseModel, Field
from sqlalchemy import and_, case, func, or_, select, update
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.database import SessionLocal, get_db
from app.core.dependencies import get_current_user
from app.core.link_preview import fetch_link_preview, first_http_url
from app.core.security import decode_access_token
from app.models.conversation import Conversation
from app.models.conversation_member import ConversationMember
from app.models.message import Message
from app.models.message_edit import MessageEdit
from app.models.message_receipt import MessageReceipt
from app.models.reaction import Reaction
from app.models.user import User
from app.schemas.reactions import ReactionCreateRequest, ReactionMutationResponse
from app.core.realtime import issue_channel_token, issue_channels_token, provider_name, publish_event, publish_user_event


router = APIRouter(tags=["messages"])
MAX_MESSAGE_LENGTH = 10_000
_typing_last_event: dict[tuple[int, int], float] = {}
_link_preview_tasks: set[asyncio.Task] = set()
logger = logging.getLogger(__name__)


class TypingRequest(BaseModel):
    active: bool


class ReadRequest(BaseModel):
    message_id: int = Field(gt=0)


def message_data(
    message: Message,
    receipt_status: str | None = None,
    receipt_summary: dict | None = None,
) -> dict:
    created_at = message.created_at
    if created_at.tzinfo is None:
        created_at = created_at.replace(tzinfo=timezone.utc)
    return {
        "id": str(message.id),
        "conversation_id": str(message.conversation_id),
        "sender_id": str(message.sender_id),
        "content": None if message.deleted_at else message.content,
        "message_type": message.message_type,
        "created_at": created_at.isoformat(),
        "reply_to_message_id": str(message.reply_to_message_id) if message.reply_to_message_id else None,
        "link_preview": _text_link_preview(message.link_preview),
        "edit_count": message.edit_count,
        "reaction_version": message.reaction_version,
        "edited_at": message.edited_at.isoformat() if message.edited_at else None,
        "deleted_at": message.deleted_at.isoformat() if message.deleted_at else None,
        "is_deleted": message.deleted_at is not None,
        "client_message_id": message.client_message_id,
        "receipt_status": receipt_status,
        "receipt_summary": receipt_summary,
    }


def _text_link_preview(preview: dict | None) -> dict | None:
    if not isinstance(preview, dict):
        return None
    return {
        key: preview.get(key)
        for key in ("url", "domain", "title", "description")
        if key in preview
    }


def _reply_previews(db: Session, messages: list[Message]) -> dict[int, dict | None]:
    reply_ids = {message.reply_to_message_id for message in messages if message.reply_to_message_id}
    if not reply_ids:
        return {}
    rows = db.execute(
        select(Message.id, Message.sender_id, Message.content, Message.deleted_at, User.display_name)
        .join(User, User.id == Message.sender_id)
        .where(Message.id.in_(reply_ids))
    ).all()
    result = {}
    for message_id, sender_id, content, deleted_at, sender_name in rows:
        result[message_id] = {
            "message_id": str(message_id),
            "sender_id": str(sender_id),
            "sender_name": sender_name,
            "content": None if deleted_at else content,
            "deleted": deleted_at is not None,
        }
    return result


def _edit_histories(db: Session, message_ids: list[int]) -> dict[int, list[dict]]:
    if not message_ids:
        return {}
    rows = db.execute(
        select(MessageEdit.message_id, MessageEdit.previous_content, MessageEdit.edited_at)
        .where(MessageEdit.message_id.in_(message_ids))
        .order_by(MessageEdit.message_id, MessageEdit.edited_at, MessageEdit.id)
    ).all()
    histories: dict[int, list[dict]] = {}
    for message_id, content, edited_at in rows:
        histories.setdefault(message_id, []).append({
            "content": content,
            "edited_at": edited_at.isoformat(),
        })
    return histories


def _full_message_data(db: Session, message: Message, user_id: int,
                       receipt_status: str | None = None, receipt_summary: dict | None = None) -> dict:
    data = message_data(message, receipt_status, receipt_summary)
    data["reply_preview"] = _reply_previews(db, [message]).get(message.reply_to_message_id)
    data["edit_history"] = _edit_histories(db, [message.id]).get(message.id, [])
    data["reactions"] = _reaction_summaries(db, [message.id], user_id).get(message.id, [])
    return data


def _validate_reply_target(db: Session, conversation_id: int, reply_to_message_id: object) -> int | None:
    if reply_to_message_id is None:
        return None
    if isinstance(reply_to_message_id, bool) or not isinstance(reply_to_message_id, int) or reply_to_message_id <= 0:
        raise HTTPException(status_code=422, detail="reply_to_message_id must be a positive integer")
    target = db.scalar(select(Message.id).where(
        Message.id == reply_to_message_id,
        Message.conversation_id == conversation_id,
    ))
    if target is None:
        raise HTTPException(status_code=404, detail="Reply message not found")
    return reply_to_message_id


def _reaction_summaries(db: Session, message_ids: list[int], current_user_id: int) -> dict[int, list[dict]]:
    if not message_ids:
        return {}
    rows = db.execute(
        select(
            Reaction.message_id,
            Reaction.emoji,
            func.count(Reaction.id),
            func.max(case((Reaction.user_id == current_user_id, 1), else_=0)),
        )
        .where(Reaction.message_id.in_(message_ids))
        .group_by(Reaction.message_id, Reaction.emoji)
        .order_by(Reaction.message_id, Reaction.emoji)
    ).all()
    summaries: dict[int, list[dict]] = {}
    for message_id, emoji, count, reacted_by_me in rows:
        summaries.setdefault(message_id, []).append({
            "emoji": emoji,
            "count": int(count),
            "reacted_by_me": bool(reacted_by_me),
        })
    return summaries


def _my_reaction(db: Session, message_id: int, user_id: int) -> str | None:
    return db.scalar(select(Reaction.emoji).where(
        Reaction.message_id == message_id, Reaction.user_id == user_id,
    ))


def _reaction_counts(db: Session, message_id: int) -> list[dict]:
    return [
        {"emoji": emoji, "count": int(count)}
        for emoji, count in db.execute(
            select(Reaction.emoji, func.count(Reaction.id))
            .where(Reaction.message_id == message_id)
            .group_by(Reaction.emoji)
            .order_by(Reaction.emoji)
        ).all()
    ]


def _receipt_summary(db: Session, message_id: int) -> dict[str, int]:
    row = db.execute(
        select(
            func.count(MessageReceipt.id),
            func.coalesce(func.sum(case((MessageReceipt.status.in_(("delivered", "read")), 1), else_=0)), 0),
            func.coalesce(func.sum(case((MessageReceipt.status == "read", 1), else_=0)), 0),
        ).where(MessageReceipt.message_id == message_id)
    ).one()
    return {"recipient_count": int(row[0]), "delivered_count": int(row[1]), "read_count": int(row[2])}


def _aggregate_receipt_status(summary: dict[str, int]) -> str:
    recipients = summary["recipient_count"]
    if recipients and summary["read_count"] == recipients:
        return "read"
    if recipients and summary["delivered_count"] == recipients:
        return "delivered"
    return "sent"


class ConnectionManager:
    def __init__(self) -> None:
        self.active: dict[int, set[WebSocket]] = {}
        self.socket_users: dict[WebSocket, int] = {}
        self.inboxes: dict[int, set[WebSocket]] = {}
        self.inbox_socket_users: dict[WebSocket, int] = {}

    async def connect(self, conversation_id: int, websocket: WebSocket, user_id: int | None = None) -> None:
        await websocket.accept(subprotocol="signal-chat")
        self.active.setdefault(conversation_id, set()).add(websocket)
        if user_id is not None:
            self.socket_users[websocket] = user_id

    def disconnect(self, conversation_id: int, websocket: WebSocket) -> None:
        connections = self.active.get(conversation_id)
        if connections is None:
            return
        connections.discard(websocket)
        self.socket_users.pop(websocket, None)
        if not connections:
            self.active.pop(conversation_id, None)

    async def disconnect_member(self, conversation_id: int, user_id: int) -> None:
        sockets = tuple(
            socket for socket in self.active.get(conversation_id, ())
            if self.socket_users.get(socket) == user_id
        )
        for socket in sockets:
            self.disconnect(conversation_id, socket)
            try:
                await socket.close(code=4403, reason="Conversation access revoked")
            except (RuntimeError, WebSocketDisconnect):
                pass

    async def broadcast(self, conversation_id: int, payload: dict) -> None:
        connections = tuple(self.active.get(conversation_id, ()))
        failed: list[WebSocket] = []
        for connection in connections:
            try:
                await connection.send_json(payload)
            except (RuntimeError, WebSocketDisconnect):
                failed.append(connection)
        for connection in failed:
            self.disconnect(conversation_id, connection)

    async def connect_inbox(self, user_id: int, websocket: WebSocket) -> None:
        await websocket.accept(subprotocol="signal-chat")
        self.inboxes.setdefault(user_id, set()).add(websocket)
        self.inbox_socket_users[websocket] = user_id

    def disconnect_inbox(self, user_id: int, websocket: WebSocket) -> None:
        connections = self.inboxes.get(user_id)
        if connections is None:
            return
        connections.discard(websocket)
        self.inbox_socket_users.pop(websocket, None)
        if not connections:
            self.inboxes.pop(user_id, None)

    async def broadcast_user(self, user_id: int, payload: dict) -> None:
        connections = tuple(self.inboxes.get(user_id, ()))
        failed: list[WebSocket] = []
        for connection in connections:
            try:
                await connection.send_json(payload)
            except (RuntimeError, WebSocketDisconnect):
                failed.append(connection)
        for connection in failed:
            self.disconnect_inbox(user_id, connection)


manager = ConnectionManager()


def _unread_rows_for_conversation(db: Session, conversation_id: int) -> dict[int, int]:
    rows = db.execute(
        select(ConversationMember.user_id, func.count(Message.id))
        .join(Message, Message.conversation_id == ConversationMember.conversation_id)
        .outerjoin(MessageReceipt, and_(MessageReceipt.message_id == Message.id,
                                        MessageReceipt.recipient_id == ConversationMember.user_id))
        .where(ConversationMember.conversation_id == conversation_id,
               ConversationMember.left_at.is_(None),
               Message.created_at >= ConversationMember.joined_at,
               Message.deleted_at.is_(None),
               Message.sender_id != ConversationMember.user_id,
               MessageReceipt.read_at.is_(None))
        .group_by(ConversationMember.user_id)
    ).all()
    return {user_id: count for user_id, count in rows}


async def _publish_unread_updates(db: Session, conversation_id: int) -> None:
    counts = _unread_rows_for_conversation(db, conversation_id)
    member_ids = db.scalars(select(ConversationMember.user_id).where(
        ConversationMember.conversation_id == conversation_id,
        ConversationMember.left_at.is_(None),
    )).all()
    for user_id in member_ids:
        await publish_user_event(user_id, {
            "type": "conversation:unread_updated",
            "data": {"conversation_id": str(conversation_id), "unread_count": counts.get(user_id, 0)},
        })


async def _publish_preview_update(db: Session, conversation_id: int, message: Message) -> None:
    event = {"type": "conversation:preview_updated", "data": _message_event_data(db, message)}
    member_ids = db.scalars(select(ConversationMember.user_id).where(
        ConversationMember.conversation_id == conversation_id,
        ConversationMember.left_at.is_(None),
    )).all()
    for user_id in member_ids:
        await publish_user_event(user_id, event)


async def _fetch_and_attach_link_preview(
    message_id: int,
    conversation_id: int,
    content: str,
    edit_count: int,
) -> None:
    try:
        preview = _text_link_preview(await fetch_link_preview(content))
        if not preview:
            return
        with SessionLocal() as db:
            attached = db.execute(
                update(Message)
                .where(
                    Message.id == message_id,
                    Message.conversation_id == conversation_id,
                    Message.content == content,
                    Message.edit_count == edit_count,
                    Message.deleted_at.is_(None),
                    Message.link_preview.is_(None),
                )
                .values(link_preview=preview)
                .execution_options(synchronize_session=False)
            )
            if attached.rowcount != 1:
                db.rollback()
                return
            db.commit()
            db.expire_all()
            message = db.get(Message, message_id)
            if message is None or message.deleted_at is not None:
                return
            event_data = _message_event_data(db, message)
        await publish_event(conversation_id, {"type": "message:preview_updated", "data": event_data})
    except Exception:
        logger.exception("Optional link preview could not be attached to message %s", message_id)


def _schedule_link_preview(
    message: Message,
    content: str,
    background_tasks: BackgroundTasks | None = None,
) -> None:
    if not first_http_url(content):
        return
    task_arguments = (
        message.id,
        message.conversation_id,
        content,
        message.edit_count,
    )
    if background_tasks is not None:
        background_tasks.add_task(_fetch_and_attach_link_preview, *task_arguments)
        return
    task = asyncio.create_task(
        _fetch_and_attach_link_preview(*task_arguments)
    )
    _link_preview_tasks.add(task)

    def finish(completed: asyncio.Task) -> None:
        _link_preview_tasks.discard(completed)
        if not completed.cancelled():
            error = completed.exception()
            if error is not None:
                logger.error(
                    "Optional link preview task failed",
                    exc_info=(type(error), error, error.__traceback__),
                )

    task.add_done_callback(finish)


@router.get("/api/conversations/{conversation_id}/messages")
def get_messages(
    conversation_id: int,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    is_member = db.scalar(
        select(ConversationMember.id).where(
            ConversationMember.conversation_id == conversation_id,
            ConversationMember.user_id == current_user.id,
            ConversationMember.left_at.is_(None),
        )
    )
    if is_member is None:
        from fastapi import HTTPException, status

        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found")

    receipt_counts = (
        select(
            MessageReceipt.message_id.label("message_id"),
            func.count(MessageReceipt.id).label("recipient_count"),
            func.coalesce(func.sum(case((MessageReceipt.status.in_(("delivered", "read")), 1), else_=0)), 0).label("delivered_count"),
            func.coalesce(func.sum(case((MessageReceipt.status == "read", 1), else_=0)), 0).label("read_count"),
        )
        .group_by(MessageReceipt.message_id)
        .subquery()
    )
    rows = db.execute(
        select(
            Message,
            MessageReceipt.status,
            receipt_counts.c.recipient_count,
            receipt_counts.c.delivered_count,
            receipt_counts.c.read_count,
        )
        .outerjoin(
            MessageReceipt,
            and_(MessageReceipt.message_id == Message.id, MessageReceipt.recipient_id == current_user.id),
        )
        .outerjoin(receipt_counts, receipt_counts.c.message_id == Message.id)
        .where(Message.conversation_id == conversation_id)
        .order_by(Message.created_at.desc(), Message.id.desc())
        .offset(offset)
        .limit(limit + 1)
    ).all()
    has_more = len(rows) > limit
    page = list(reversed(rows[:limit]))
    page_messages = [row[0] for row in page]
    page_ids = [message.id for message in page_messages]
    reaction_summaries = _reaction_summaries(db, page_ids, current_user.id)
    reply_previews = _reply_previews(db, page_messages)
    edit_histories = _edit_histories(db, page_ids)
    return {
        "messages": [
            {
                **message_data(
                    message,
                    _aggregate_receipt_status({
                        "recipient_count": recipient_count or 0,
                        "delivered_count": delivered_count or 0,
                        "read_count": read_count or 0,
                    }) if message.sender_id == current_user.id else receipt_status,
                    {"recipient_count": recipient_count or 0, "delivered_count": delivered_count or 0, "read_count": read_count or 0},
                ),
                "reactions": reaction_summaries.get(message.id, []),
                "reply_preview": reply_previews.get(message.reply_to_message_id),
                "edit_history": edit_histories.get(message.id, []),
            }
            for message, receipt_status, recipient_count, delivered_count, read_count in page
        ],
        "has_more": has_more,
        "next_cursor": offset + limit if has_more else None,
    }


def _reaction_target(db: Session, conversation_id: int, message_id: int, user_id: int) -> Message:
    _require_membership(db, conversation_id, user_id)
    message = db.scalar(select(Message).where(
        Message.id == message_id,
        Message.conversation_id == conversation_id,
    ))
    if message is None:
        raise HTTPException(status_code=404, detail="Message not found")
    return message


def _reaction_mutation_response(db: Session, message_id: int, user_id: int) -> ReactionMutationResponse:
    message = db.get(Message, message_id)
    return ReactionMutationResponse(
        message_id=str(message_id),
        reactions=_reaction_summaries(db, [message_id], user_id).get(message_id, []),
        my_reaction=_my_reaction(db, message_id, user_id),
        reaction_version=message.reaction_version if message else 0,
    )


def _increment_reaction_version(db: Session, message_id: int) -> None:
    db.execute(update(Message).where(Message.id == message_id).values(
        reaction_version=Message.reaction_version + 1,
    ))


@router.post(
    "/api/conversations/{conversation_id}/messages/{message_id}/reactions",
    response_model=ReactionMutationResponse,
)
async def set_message_reaction(
    conversation_id: int,
    message_id: int,
    payload: ReactionCreateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ReactionMutationResponse:
    _reaction_target(db, conversation_id, message_id, current_user.id)
    reaction = db.scalar(select(Reaction).where(
        Reaction.message_id == message_id,
        Reaction.user_id == current_user.id,
    ))
    previous_emoji = reaction.emoji if reaction else None
    if previous_emoji != payload.emoji:
        if reaction is None:
            reaction = Reaction(message_id=message_id, user_id=current_user.id, emoji=payload.emoji)
            db.add(reaction)
        else:
            reaction.emoji = payload.emoji
        try:
            _increment_reaction_version(db, message_id)
            db.commit()
        except IntegrityError:
            db.rollback()
            reaction = db.scalar(select(Reaction).where(
                Reaction.message_id == message_id,
                Reaction.user_id == current_user.id,
            ))
            if reaction is None:
                raise HTTPException(status_code=409, detail="Reaction could not be saved") from None
            previous_emoji = reaction.emoji
            if previous_emoji == payload.emoji:
                return _reaction_mutation_response(db, message_id, current_user.id)
            reaction.emoji = payload.emoji
            _increment_reaction_version(db, message_id)
            db.commit()
        message = db.get(Message, message_id)
        db.refresh(message)
        reaction_version = message.reaction_version
        result = _reaction_mutation_response(db, message_id, current_user.id)
        final_counts = _reaction_counts(db, message_id)
        if previous_emoji and previous_emoji != payload.emoji:
            await publish_event(conversation_id, {"type": "message:reaction_removed", "data": {
                "conversation_id": str(conversation_id), "message_id": str(message_id),
                "user_id": str(current_user.id), "emoji": previous_emoji,
                "actor_reaction": payload.emoji, "reactions": final_counts,
                "reaction_version": reaction_version,
            }})
        await publish_event(conversation_id, {"type": "message:reaction_added", "data": {
            "conversation_id": str(conversation_id), "message_id": str(message_id),
            "user_id": str(current_user.id), "emoji": payload.emoji,
            "actor_reaction": payload.emoji, "reactions": final_counts,
            "reaction_version": reaction_version,
        }})
        return result
    return _reaction_mutation_response(db, message_id, current_user.id)


@router.delete(
    "/api/conversations/{conversation_id}/messages/{message_id}/reactions",
    response_model=ReactionMutationResponse,
)
async def remove_message_reaction(
    conversation_id: int,
    message_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ReactionMutationResponse:
    _reaction_target(db, conversation_id, message_id, current_user.id)
    reaction = db.scalar(select(Reaction).where(
        Reaction.message_id == message_id,
        Reaction.user_id == current_user.id,
    ))
    if reaction is not None:
        removed_emoji = reaction.emoji
        db.delete(reaction)
        _increment_reaction_version(db, message_id)
        db.commit()
        message = db.get(Message, message_id)
        db.refresh(message)
        result = _reaction_mutation_response(db, message_id, current_user.id)
        await publish_event(conversation_id, {"type": "message:reaction_removed", "data": {
            "conversation_id": str(conversation_id), "message_id": str(message_id),
            "user_id": str(current_user.id), "emoji": removed_emoji,
            "actor_reaction": None, "reactions": _reaction_counts(db, message_id),
            "reaction_version": message.reaction_version,
        }})
        return result
    return _reaction_mutation_response(db, message_id, current_user.id)


def _require_membership(db: Session, conversation_id: int, user_id: int) -> None:
    member = db.scalar(select(ConversationMember.id).where(
        ConversationMember.conversation_id == conversation_id,
        ConversationMember.user_id == user_id,
        ConversationMember.left_at.is_(None),
    ))
    if member is None:
        raise HTTPException(status_code=404, detail="Conversation not found")


def _create_recipient_receipts(db: Session, message: Message) -> None:
    recipients = db.scalars(select(ConversationMember.user_id).where(
        ConversationMember.conversation_id == message.conversation_id,
        ConversationMember.left_at.is_(None),
        ConversationMember.user_id != message.sender_id,
    )).all()
    for recipient_id in recipients:
        exists = db.scalar(select(MessageReceipt.id).where(
            MessageReceipt.message_id == message.id,
            MessageReceipt.recipient_id == recipient_id,
        ))
        if exists is None:
            db.add(MessageReceipt(message_id=message.id, recipient_id=recipient_id, status="sent"))


@router.post("/api/conversations/{conversation_id}/messages")
async def create_message(
    conversation_id: int,
    payload: dict,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    background_tasks: BackgroundTasks = None,
) -> dict:
    _require_membership(db, conversation_id, current_user.id)
    content, client_message_id = payload.get("content"), payload.get("client_message_id")
    if not isinstance(content, str) or not content.strip() or len(content) > MAX_MESSAGE_LENGTH:
        raise HTTPException(status_code=422, detail="Message must contain 1 to 10000 characters")
    if not isinstance(client_message_id, str) or not 1 <= len(client_message_id) <= 100:
        raise HTTPException(status_code=422, detail="A valid client_message_id is required")
    reply_to_message_id = _validate_reply_target(db, conversation_id, payload.get("reply_to_message_id"))
    message = db.scalar(select(Message).where(
        Message.conversation_id == conversation_id,
        Message.sender_id == current_user.id,
        Message.client_message_id == client_message_id,
    ))
    created_new_message = message is None
    if message is None:
        conversation = db.get(Conversation, conversation_id)
        if conversation is None:
            raise HTTPException(status_code=404, detail="Conversation not found")
        message = Message(conversation_id=conversation_id, sender_id=current_user.id,
                          content=content.strip(), message_type="text", client_message_id=client_message_id,
                          reply_to_message_id=reply_to_message_id)
        conversation.updated_at = datetime.now(timezone.utc)
        db.add(message)
        try:
            db.flush()
            _create_recipient_receipts(db, message)
            db.commit()
            db.refresh(message)
        except IntegrityError:
            db.rollback()
            message = db.scalar(select(Message).where(
                Message.conversation_id == conversation_id,
                Message.sender_id == current_user.id,
                Message.client_message_id == client_message_id,
            ))
            if message is None:
                raise HTTPException(status_code=409, detail="Message could not be saved")
    summary = _receipt_summary(db, message.id)
    status_value = _aggregate_receipt_status(summary)
    event = {"type": "message:new", "data": _full_message_data(db, message, current_user.id, status_value, summary)}
    await publish_event(conversation_id, event)
    await _publish_preview_update(db, conversation_id, message)
    await publish_event(conversation_id, {"type": "conversation:unread_updated", "data": {"conversation_id": str(conversation_id)}})
    await _publish_unread_updates(db, conversation_id)
    result = _full_message_data(db, message, current_user.id, status_value, summary)
    if created_new_message:
        if background_tasks is None:
            _schedule_link_preview(message, content.strip())
        else:
            _schedule_link_preview(message, content.strip(), background_tasks)
    return result


def _owned_message(db: Session, conversation_id: int, message_id: int, current_user_id: int) -> Message:
    _require_membership(db, conversation_id, current_user_id)
    message = db.scalar(select(Message).where(
        Message.id == message_id,
        Message.conversation_id == conversation_id,
    ))
    if message is None:
        raise HTTPException(status_code=404, detail="Message not found")
    if message.sender_id != current_user_id:
        raise HTTPException(status_code=403, detail="Only the sender can change this message")
    return message


def _message_event_data(db: Session, message: Message) -> dict:
    summary = _receipt_summary(db, message.id)
    data = message_data(message, _aggregate_receipt_status(summary), summary)
    data["reply_preview"] = _reply_previews(db, [message]).get(message.reply_to_message_id)
    data["edit_history"] = _edit_histories(db, [message.id]).get(message.id, [])
    return data


def _within_message_window(message: Message, now: datetime) -> bool:
    created_at = message.created_at
    if created_at.tzinfo is None:
        created_at = created_at.replace(tzinfo=timezone.utc)
    return created_at <= now <= created_at + timedelta(hours=24)


@router.patch("/api/conversations/{conversation_id}/messages/{message_id}")
async def edit_message(
    conversation_id: int,
    message_id: int,
    payload: dict,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    background_tasks: BackgroundTasks = None,
) -> dict:
    message = _owned_message(db, conversation_id, message_id, current_user.id)
    if message.deleted_at is not None:
        raise HTTPException(status_code=409, detail="Deleted messages cannot be edited")
    content = payload.get("content")
    if not isinstance(content, str) or not content.strip() or len(content) > MAX_MESSAGE_LENGTH:
        raise HTTPException(status_code=422, detail="Message must contain 1 to 10000 characters")
    content = content.strip()
    if content == message.content:
        summary = _receipt_summary(db, message.id)
        return _full_message_data(db, message, current_user.id,
                                  _aggregate_receipt_status(summary), summary)

    now = datetime.now(timezone.utc)
    if not _within_message_window(message, now):
        raise HTTPException(status_code=409, detail="Messages can only be edited within 24 hours")
    edit_count = db.scalar(select(func.count(MessageEdit.id)).where(MessageEdit.message_id == message_id)) or 0
    if edit_count >= 10:
        raise HTTPException(status_code=409, detail="This message has reached the edit limit")

    previous_content = message.content or ""
    db.add(MessageEdit(message_id=message.id, editor_id=current_user.id,
                       previous_content=previous_content, edited_at=now))
    message.content = content
    message.edited_at = now
    message.edit_count = edit_count + 1
    message.link_preview = None
    conversation = db.get(Conversation, conversation_id)
    if conversation:
        conversation.updated_at = now
    db.commit()
    db.refresh(message)

    summary = _receipt_summary(db, message.id)
    result = _full_message_data(db, message, current_user.id,
                                _aggregate_receipt_status(summary), summary)
    await publish_event(conversation_id, {"type": "message:updated", "data": _message_event_data(db, message)})
    await _publish_preview_update(db, conversation_id, message)
    if background_tasks is None:
        _schedule_link_preview(message, content)
    else:
        _schedule_link_preview(message, content, background_tasks)
    return result


@router.delete("/api/conversations/{conversation_id}/messages/{message_id}")
async def delete_message_for_everyone(
    conversation_id: int,
    message_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    message = _owned_message(db, conversation_id, message_id, current_user.id)
    if message.deleted_at is None:
        now = datetime.now(timezone.utc)
        if not _within_message_window(message, now):
            raise HTTPException(status_code=409, detail="Messages can only be deleted within 24 hours")
        # Keep the non-empty text constraint valid on existing databases too.
        message.content = "Message deleted"
        message.link_preview = None
        message.deleted_at = now
        conversation = db.get(Conversation, conversation_id)
        if conversation:
            conversation.updated_at = now
        db.commit()
        db.refresh(message)
        await publish_event(conversation_id, {"type": "message:deleted", "data": _message_event_data(db, message)})
        await _publish_preview_update(db, conversation_id, message)
    summary = _receipt_summary(db, message.id)
    return _full_message_data(db, message, current_user.id,
                              _aggregate_receipt_status(summary), summary)


@router.get("/api/conversations/unread-counts")
def unread_counts(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    rows = db.execute(
        select(ConversationMember.conversation_id, func.count(Message.id))
        .join(Message, Message.conversation_id == ConversationMember.conversation_id)
        .outerjoin(MessageReceipt, and_(MessageReceipt.message_id == Message.id,
                                        MessageReceipt.recipient_id == current_user.id))
        .where(ConversationMember.user_id == current_user.id,
               ConversationMember.left_at.is_(None),
               Message.created_at >= ConversationMember.joined_at,
               Message.deleted_at.is_(None),
               Message.sender_id != current_user.id,
               MessageReceipt.read_at.is_(None))
        .group_by(ConversationMember.conversation_id)
    ).all()
    conversations = [{"conversation_id": str(conversation_id), "unread_count": count}
                     for conversation_id, count in rows]
    return {"conversations": conversations, "total_unread": sum(row["unread_count"] for row in conversations)}


@router.post("/api/conversations/{conversation_id}/messages/{message_id}/delivered")
async def acknowledge_delivered(conversation_id: int, message_id: int,
                                current_user: User = Depends(get_current_user),
                                db: Session = Depends(get_db)) -> dict:
    _require_membership(db, conversation_id, current_user.id)
    message = db.get(Message, message_id)
    if message is None or message.conversation_id != conversation_id:
        raise HTTPException(status_code=404, detail="Message not found")
    if message.sender_id == current_user.id:
        raise HTTPException(status_code=409, detail="A sender cannot acknowledge their own message")
    receipt = db.scalar(select(MessageReceipt).where(MessageReceipt.message_id == message_id,
                                                     MessageReceipt.recipient_id == current_user.id))
    if receipt is None:
        receipt = MessageReceipt(message_id=message_id, recipient_id=current_user.id, status="sent")
        db.add(receipt)
        try:
            db.flush()
        except IntegrityError:
            # A concurrent read/delivery acknowledgement may have inserted the
            # unique receipt after the lookup. Reload its committed state.
            db.rollback()
            receipt = db.scalar(select(MessageReceipt).where(
                MessageReceipt.message_id == message_id,
                MessageReceipt.recipient_id == current_user.id,
            ))
            if receipt is None:
                raise
    if receipt.status == "sent":
        # Make the transition conditional in SQL. A concurrent read may have
        # advanced this row since the ORM object was loaded; never regress it.
        db.execute(update(MessageReceipt).where(
            MessageReceipt.id == receipt.id,
            MessageReceipt.status == "sent",
        ).values(
            status="delivered",
            delivered_at=datetime.now(timezone.utc),
        ))
        db.commit()
    db.refresh(receipt)
    summary = _receipt_summary(db, message_id)
    result = {"message_id": str(message_id), "recipient_id": str(current_user.id),
              "status": receipt.status, "delivered_at": receipt.delivered_at.isoformat() if receipt.delivered_at else None,
              "read_at": receipt.read_at.isoformat() if receipt.read_at else None,
              "receipt_summary": summary}
    await publish_event(conversation_id, {"type": "message:delivered", "data": result})
    return result


@router.post("/api/conversations/{conversation_id}/read")
async def acknowledge_read(conversation_id: int, payload: ReadRequest,
                           current_user: User = Depends(get_current_user),
                           db: Session = Depends(get_db)) -> dict:
    _require_membership(db, conversation_id, current_user.id)
    cursor_message = db.get(Message, payload.message_id)
    if cursor_message is None or cursor_message.conversation_id != conversation_id:
        raise HTTPException(status_code=404, detail="Message not found")
    now = datetime.now(timezone.utc)
    messages = db.scalars(select(Message).where(
        Message.conversation_id == conversation_id, Message.sender_id != current_user.id,
        or_(Message.created_at < cursor_message.created_at,
            and_(Message.created_at == cursor_message.created_at, Message.id <= cursor_message.id)),
    )).all()
    changed: list[int] = []
    for message in messages:
        receipt = db.scalar(select(MessageReceipt).where(MessageReceipt.message_id == message.id,
                                                         MessageReceipt.recipient_id == current_user.id))
        if receipt is None:
            receipt = MessageReceipt(message_id=message.id, recipient_id=current_user.id, status="sent")
            db.add(receipt)
        if receipt.status != "read":
            receipt.status = "read"
            receipt.delivered_at = receipt.delivered_at or now
            receipt.read_at = now
            changed.append(message.id)
    db.commit()
    if changed:
        receipts = [{"message_id": str(message_id), "receipt_summary": _receipt_summary(db, message_id)} for message_id in changed]
        await publish_event(conversation_id, {"type": "message:read", "data": {
            "message_ids": [str(message_id) for message_id in changed],
            "recipient_id": str(current_user.id), "read_at": now.isoformat(), "receipts": receipts}})
        await publish_event(conversation_id, {"type": "conversation:unread_updated", "data": {"conversation_id": str(conversation_id)}})
        await _publish_unread_updates(db, conversation_id)
    return {"conversation_id": str(conversation_id), "through_message_id": str(payload.message_id),
            "read_message_ids": [str(message_id) for message_id in changed], "read_at": now.isoformat()}


@router.post("/api/conversations/{conversation_id}/typing")
async def typing_activity(conversation_id: int, payload: TypingRequest,
                          current_user: User = Depends(get_current_user),
                          db: Session = Depends(get_db)) -> dict:
    _require_membership(db, conversation_id, current_user.id)
    provider = provider_name()
    if provider == "unconfigured":
        raise HTTPException(status_code=503, detail="Realtime provider is not configured")
    now = time.monotonic()
    key = (conversation_id, current_user.id)
    previous = _typing_last_event.get(key, 0)
    if payload.active and now - previous < 0.8:
        return {"ok": True, "throttled": True}
    if payload.active:
        _typing_last_event[key] = now
    else:
        _typing_last_event.pop(key, None)
    if len(_typing_last_event) > 2048:
        for stale_key, timestamp in list(_typing_last_event.items()):
            if now - timestamp > 60:
                _typing_last_event.pop(stale_key, None)
    if provider == "local":
        await manager.broadcast(conversation_id, {"type": "typing:start" if payload.active else "typing:stop",
                                                 "data": {"user_id": str(current_user.id)}})
        return {"ok": True}
    await publish_event(conversation_id, {"type": "typing:start" if payload.active else "typing:stop",
                                          "data": {"user_id": str(current_user.id)}}, ephemeral=True)
    return {"ok": True}


@router.get("/api/conversations/{conversation_id}/realtime-token")
def realtime_token(conversation_id: int, current_user: User = Depends(get_current_user),
                   db: Session = Depends(get_db)) -> dict:
    _require_membership(db, conversation_id, current_user.id)
    if provider_name() != "ably":
        raise HTTPException(
            status_code=503,
            detail="Realtime is unavailable: configure REALTIME_PROVIDER=ably on Vercel",
        )
    token = issue_channel_token(current_user.id, conversation_id)
    return {"token": token, "expires_at": int(time.time()) + 3600}


@router.get("/api/realtime-token")
def realtime_inbox_token(current_user: User = Depends(get_current_user),
                         db: Session = Depends(get_db)) -> dict:
    if provider_name() != "ably":
        raise HTTPException(
            status_code=503,
            detail="Realtime is unavailable: configure REALTIME_PROVIDER=ably on Vercel",
        )
    conversation_ids = db.scalars(select(ConversationMember.conversation_id).where(
        ConversationMember.user_id == current_user.id,
        ConversationMember.left_at.is_(None),
    )).all()
    token = issue_channels_token(current_user.id, conversation_ids)
    return {"token": token, "expires_at": int(time.time()) + 3600}


def _authenticate_websocket(token: str | None, db: Session) -> User | None:
    if not token:
        return None
    try:
        claims = decode_access_token(token)
        subject = claims.get("sub")
        if not isinstance(subject, str) or not subject.isascii() or not subject.isdecimal():
            return None
        user_id = int(subject)
        return db.get(User, user_id) if user_id > 0 else None
    except (jwt.PyJWTError, RuntimeError, TypeError, ValueError):
        return None


@router.websocket("/ws/inbox")
async def inbox_socket(websocket: WebSocket) -> None:
    if os.getenv("VERCEL"):
        await websocket.close(code=1013, reason="Use the managed realtime provider")
        return
    db = SessionLocal()
    protocols = websocket.headers.get("sec-websocket-protocol", "").split(",")
    token = next(
        (protocol.strip()[7:] for protocol in protocols if protocol.strip().startswith("bearer.")),
        None,
    )
    user = _authenticate_websocket(token, db)
    if user is None:
        await websocket.close(code=4401, reason="Authentication required")
        db.close()
        return
    user_id = user.id
    await manager.connect_inbox(user_id, websocket)
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        pass
    finally:
        manager.disconnect_inbox(user_id, websocket)
        db.close()


@router.websocket("/ws/chat/{conversation_id}")
async def chat_socket(websocket: WebSocket, conversation_id: int) -> None:
    if os.getenv("VERCEL"):
        await websocket.close(code=1013, reason="Use the managed realtime provider")
        return
    db = SessionLocal()
    protocols = websocket.headers.get("sec-websocket-protocol", "").split(",")
    token = next(
        (protocol.strip()[7:] for protocol in protocols if protocol.strip().startswith("bearer.")),
        None,
    )
    user = _authenticate_websocket(token, db)
    if user is None:
        await websocket.close(code=4401, reason="Authentication required")
        db.close()
        return
    membership = db.scalar(
        select(ConversationMember.id).where(
            ConversationMember.conversation_id == conversation_id,
            ConversationMember.user_id == user.id,
            ConversationMember.left_at.is_(None),
        )
    )
    if membership is None:
        await websocket.close(code=4403, reason="Conversation access denied")
        db.close()
        return

    await manager.connect(conversation_id, websocket, user.id)
    try:
        while True:
            raw = await websocket.receive_text()
            still_member = db.scalar(
                select(ConversationMember.id).where(
                    ConversationMember.conversation_id == conversation_id,
                    ConversationMember.user_id == user.id,
                    ConversationMember.left_at.is_(None),
                )
            )
            if still_member is None:
                await websocket.close(code=4403, reason="Conversation access revoked")
                break
            try:
                payload = json.loads(raw)
            except (json.JSONDecodeError, TypeError):
                await websocket.send_json({"type": "error", "detail": "Invalid JSON payload"})
                continue
            if not isinstance(payload, dict) or payload.get("type") != "message":
                await websocket.send_json({"type": "error", "detail": "Unsupported event"})
                continue
            content = payload.get("content")
            client_message_id = payload.get("client_message_id")
            if not isinstance(content, str) or not content.strip() or len(content) > MAX_MESSAGE_LENGTH:
                await websocket.send_json({"type": "error", "detail": "Message must contain 1 to 10000 characters"})
                continue
            if not isinstance(client_message_id, str) or not 1 <= len(client_message_id) <= 100:
                await websocket.send_json({"type": "error", "detail": "A valid client_message_id is required"})
                continue
            content = content.strip()
            message = db.scalar(
                select(Message).where(
                    Message.conversation_id == conversation_id,
                    Message.sender_id == user.id,
                    Message.client_message_id == client_message_id,
                )
            )
            created_new_message = message is None
            if message is None:
                conversation = db.get(Conversation, conversation_id)
                if conversation is None:
                    await websocket.send_json({"type": "error", "detail": "Conversation not found"})
                    continue
                message = Message(
                    conversation_id=conversation_id,
                    sender_id=user.id,
                    content=content,
                    message_type="text",
                    client_message_id=client_message_id,
                )
                conversation.updated_at = datetime.now(timezone.utc)
                db.add(message)
                try:
                    db.flush()
                    _create_recipient_receipts(db, message)
                    db.commit()
                    db.refresh(message)
                except IntegrityError:
                    db.rollback()
                    message = db.scalar(
                        select(Message).where(
                            Message.conversation_id == conversation_id,
                            Message.sender_id == user.id,
                            Message.client_message_id == client_message_id,
                        )
                    )
                    if message is None:
                        await websocket.send_json({"type": "error", "detail": "Message could not be saved"})
                        continue
                except SQLAlchemyError:
                    db.rollback()
                    await websocket.send_json({"type": "error", "detail": "Message could not be saved"})
                    continue
            summary = _receipt_summary(db, message.id)
            await manager.broadcast(conversation_id, {"type": "message", "data": message_data(message, _aggregate_receipt_status(summary), summary)})
            await manager.broadcast(conversation_id, {"type": "conversation:unread_updated", "data": {"conversation_id": str(conversation_id)}})
            await _publish_preview_update(db, conversation_id, message)
            await _publish_unread_updates(db, conversation_id)
            if created_new_message:
                _schedule_link_preview(message, content)
    except WebSocketDisconnect:
        pass
    finally:
        manager.disconnect(conversation_id, websocket)
        db.close()
