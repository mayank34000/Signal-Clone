from __future__ import annotations

import json
from datetime import datetime, timezone

import jwt
from fastapi import APIRouter, Depends, Query, WebSocket, WebSocketDisconnect
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.database import SessionLocal, get_db
from app.core.dependencies import get_current_user
from app.core.security import decode_access_token
from app.models.conversation import Conversation
from app.models.conversation_member import ConversationMember
from app.models.message import Message
from app.models.user import User


router = APIRouter(tags=["messages"])
MAX_MESSAGE_LENGTH = 10_000


def message_data(message: Message) -> dict:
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

    rows = db.scalars(
        select(Message)
        .where(Message.conversation_id == conversation_id)
        .order_by(Message.created_at.desc(), Message.id.desc())
        .offset(offset)
        .limit(limit + 1)
    ).all()
    has_more = len(rows) > limit
    page = list(reversed(rows[:limit]))
    return {
        "messages": [message_data(message) for message in page],
        "has_more": has_more,
        "next_cursor": offset + limit if has_more else None,
    }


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
