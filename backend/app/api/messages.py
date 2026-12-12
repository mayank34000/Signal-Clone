from __future__ import annotations

import json
import os
import time
from datetime import datetime, timezone

import jwt
from fastapi import APIRouter, Depends, HTTPException, Query, WebSocket, WebSocketDisconnect, status
from pydantic import BaseModel, Field
from sqlalchemy import and_, func, or_, select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.database import SessionLocal, get_db
from app.core.dependencies import get_current_user
from app.core.security import decode_access_token
from app.models.conversation import Conversation
from app.models.conversation_member import ConversationMember
from app.models.message import Message
from app.models.message_receipt import MessageReceipt
from app.models.user import User
from app.core.realtime import issue_channel_token, issue_channels_token, provider_name, publish_event


router = APIRouter(tags=["messages"])
MAX_MESSAGE_LENGTH = 10_000
_typing_last_event: dict[tuple[int, int], float] = {}


class TypingRequest(BaseModel):
    active: bool


class ReadRequest(BaseModel):
    message_id: int = Field(gt=0)


def message_data(message: Message, receipt_status: str | None = None) -> dict:
    created_at = message.created_at
    if created_at.tzinfo is None:
        created_at = created_at.replace(tzinfo=timezone.utc)
    return {
        "id": str(message.id),
        "conversation_id": str(message.conversation_id),
        "sender_id": str(message.sender_id),
        "content": message.content,
        "created_at": created_at.isoformat(),
        "client_message_id": message.client_message_id,
        "receipt_status": receipt_status,
    }


class ConnectionManager:
    def __init__(self) -> None:
        self.active: dict[int, set[WebSocket]] = {}

    async def connect(self, conversation_id: int, websocket: WebSocket) -> None:
        await websocket.accept(subprotocol="signal-chat")
        self.active.setdefault(conversation_id, set()).add(websocket)

    def disconnect(self, conversation_id: int, websocket: WebSocket) -> None:
        connections = self.active.get(conversation_id)
        if connections is None:
            return
        connections.discard(websocket)
        if not connections:
            self.active.pop(conversation_id, None)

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


manager = ConnectionManager()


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

    rows = db.execute(
        select(Message, MessageReceipt.status)
        .outerjoin(
            MessageReceipt,
            and_(MessageReceipt.message_id == Message.id, or_(
                and_(Message.sender_id == current_user.id, MessageReceipt.recipient_id != current_user.id),
                and_(Message.sender_id != current_user.id, MessageReceipt.recipient_id == current_user.id),
            )),
        )
        .where(Message.conversation_id == conversation_id)
        .order_by(Message.created_at.desc(), Message.id.desc())
        .offset(offset)
        .limit(limit + 1)
    ).all()
    has_more = len(rows) > limit
    page = list(reversed(rows[:limit]))
    return {
        "messages": [message_data(message, receipt_status) for message, receipt_status in page],
        "has_more": has_more,
        "next_cursor": offset + limit if has_more else None,
    }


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
) -> dict:
    _require_membership(db, conversation_id, current_user.id)
    content, client_message_id = payload.get("content"), payload.get("client_message_id")
    if not isinstance(content, str) or not content.strip() or len(content) > MAX_MESSAGE_LENGTH:
        raise HTTPException(status_code=422, detail="Message must contain 1 to 10000 characters")
    if not isinstance(client_message_id, str) or not 1 <= len(client_message_id) <= 100:
        raise HTTPException(status_code=422, detail="A valid client_message_id is required")
    message = db.scalar(select(Message).where(
        Message.conversation_id == conversation_id,
        Message.sender_id == current_user.id,
        Message.client_message_id == client_message_id,
    ))
    if message is None:
        conversation = db.get(Conversation, conversation_id)
        if conversation is None:
            raise HTTPException(status_code=404, detail="Conversation not found")
        message = Message(conversation_id=conversation_id, sender_id=current_user.id,
                          content=content.strip(), message_type="text", client_message_id=client_message_id)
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
    event = {"type": "message:new", "data": message_data(message, "sent")}
    await publish_event(conversation_id, event)
    await publish_event(conversation_id, {"type": "conversation:unread_updated", "data": {"conversation_id": str(conversation_id)}})
    return message_data(message, "sent")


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
    if receipt.status == "sent":
        receipt.status = "delivered"
        receipt.delivered_at = datetime.now(timezone.utc)
        db.commit()
    result = {"message_id": str(message_id), "recipient_id": str(current_user.id),
              "status": receipt.status, "delivered_at": receipt.delivered_at.isoformat() if receipt.delivered_at else None,
              "read_at": receipt.read_at.isoformat() if receipt.read_at else None}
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
        await publish_event(conversation_id, {"type": "message:read", "data": {
            "message_ids": [str(message_id) for message_id in changed],
            "recipient_id": str(current_user.id), "read_at": now.isoformat()}})
        await publish_event(conversation_id, {"type": "conversation:unread_updated", "data": {"conversation_id": str(conversation_id)}})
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
        raise HTTPException(status_code=404, detail="Managed realtime is not enabled")
    token = issue_channel_token(current_user.id, conversation_id)
    return {"token": token, "expires_at": int(time.time()) + 3600}


@router.get("/api/realtime-token")
def realtime_inbox_token(current_user: User = Depends(get_current_user),
                         db: Session = Depends(get_db)) -> dict:
    if provider_name() != "ably":
        raise HTTPException(status_code=404, detail="Managed realtime is not enabled")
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

    await manager.connect(conversation_id, websocket)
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
            await manager.broadcast(conversation_id, {"type": "message", "data": message_data(message)})
    except WebSocketDisconnect:
        pass
    finally:
        manager.disconnect(conversation_id, websocket)
        db.close()
