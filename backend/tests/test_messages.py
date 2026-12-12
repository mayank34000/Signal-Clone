import os
import tempfile
import unittest
import json
import importlib
import sys
from pathlib import Path
from unittest.mock import patch

from fastapi import HTTPException
from sqlalchemy import create_engine, event, select, func
from sqlalchemy.orm import sessionmaker
from starlette.websockets import WebSocketDisconnect

from app.core.security import create_access_token


JWT_SECRET = "test-only-secret-key-for-jwt-signing-32bytes"


class FakeWebSocket:
    def __init__(self, payloads=()):
        self.payloads = list(payloads)
        self.sent = []
        self.accepted = False
        self.close_code = None
        self.headers = {}

    async def accept(self, subprotocol=None):
        self.accepted = True

    async def close(self, code=1000, reason=None):
        self.close_code = code

    async def receive_text(self):
        if self.payloads:
            return self.payloads.pop(0)
        raise WebSocketDisconnect(code=1000)

    async def send_json(self, data):
        self.sent.append(data)


def run_immediate(coroutine):
    """Run endpoint paths whose fake websocket operations never suspend."""
    try:
        coroutine.send(None)
    except StopIteration as completed:
        return completed.value
    raise AssertionError("Fake websocket unexpectedly suspended")


class MessageApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.secret_patch = patch.dict(os.environ, {"JWT_SECRET_KEY": JWT_SECRET})
        cls.secret_patch.start()
        cls.engine = create_engine(
            f"sqlite:///{(Path(cls.temp.name) / 'messages.db').as_posix()}",
            connect_args={"check_same_thread": False},
        )

        @event.listens_for(cls.engine, "connect")
        def sqlite_foreign_keys(connection, _):
            connection.execute("PRAGMA foreign_keys=ON")

        cls.database = importlib.import_module("app.core.database")
        models = importlib.import_module("app.models")
        cls.User = models.User
        cls.Conversation = models.Conversation
        cls.ConversationMember = models.ConversationMember
        cls.Message = models.Message
        cls.message_api = importlib.import_module("app.api.messages")
        cls.message_api.manager.active.clear()
        cls.database.Base.metadata.create_all(cls.engine)
        cls.SessionLocal = sessionmaker(autoflush=False, autocommit=False, bind=cls.engine)
        cls.session_patch = patch.object(cls.message_api, "SessionLocal", cls.SessionLocal)
        cls.session_patch.start()

    @classmethod
    def tearDownClass(cls):
        cls.session_patch.stop()
        cls.engine.dispose()
        cls.secret_patch.stop()
        cls.temp.cleanup()
        for module_name in ("app.api.messages", "app.core.dependencies"):
            sys.modules.pop(module_name, None)
        for module_name in tuple(sys.modules):
            if module_name == "app.models" or module_name.startswith("app.models."):
                sys.modules.pop(module_name, None)

    def setUp(self):
        self.message_api.manager.active.clear()
        with self.SessionLocal() as session:
            for table in reversed(self.database.Base.metadata.sorted_tables):
                session.execute(table.delete())
            alice = self.User(username="alice", display_name="Alice", password_hash="hash")
            bob = self.User(username="bob", display_name="Bob", password_hash="hash")
            outsider = self.User(username="eve", display_name="Eve", password_hash="hash")
            session.add_all([alice, bob, outsider])
            session.flush()
            conversation = self.Conversation(conversation_type="direct", creator_id=alice.id)
            other = self.Conversation(conversation_type="direct", creator_id=alice.id)
            session.add_all([conversation, other])
            session.flush()
            session.add_all([
                self.ConversationMember(conversation_id=conversation.id, user_id=alice.id),
                self.ConversationMember(conversation_id=conversation.id, user_id=bob.id),
                self.ConversationMember(conversation_id=other.id, user_id=outsider.id),
            ])
            session.commit()
            self.alice_id, self.bob_id, self.outsider_id = alice.id, bob.id, outsider.id
            self.conversation_id, self.other_id = conversation.id, other.id
        self.alice_token = create_access_token(str(self.alice_id))
        self.bob_token = create_access_token(str(self.bob_id))
        self.outsider_token = create_access_token(str(self.outsider_id))

    def count_messages(self):
        with self.SessionLocal() as session:
            return session.scalar(select(func.count()).select_from(self.Message))

    def test_authenticated_members_connect_and_receive_persisted_broadcast(self):
        bob = FakeWebSocket()
        run_immediate(self.message_api.manager.connect(self.conversation_id, bob))
        alice = FakeWebSocket([json.dumps({"type": "message", "content": "Hello", "client_message_id": "abc"})])
        alice.headers = {"sec-websocket-protocol": f"signal-chat, bearer.{self.alice_token}"}
        run_immediate(self.message_api.chat_socket(alice, self.conversation_id))
        self.assertEqual(alice.sent, bob.sent)
        event = alice.sent[0]
        self.assertEqual(event["type"], "message")
        self.assertEqual(event["data"]["sender_id"], str(self.alice_id))
        self.assertEqual(event["data"]["content"], "Hello")
        self.assertTrue(event["data"]["created_at"])
        self.assertEqual(self.count_messages(), 1)
        self.assertTrue(alice.accepted)
        self.assertIn(self.conversation_id, self.message_api.manager.active)
        self.assertEqual(self.message_api.manager.active[self.conversation_id], {bob})

    def test_unauthenticated_and_nonmember_connections_are_rejected(self):
        for token, code in ((None, 4401), (self.outsider_token, 4403)):
            socket = FakeWebSocket()
            if token:
                socket.headers = {"sec-websocket-protocol": f"signal-chat, bearer.{token}"}
            run_immediate(self.message_api.chat_socket(socket, self.conversation_id))
            self.assertEqual(socket.close_code, code)

    def test_duplicate_client_id_broadcasts_same_saved_message_once(self):
        event = {"type": "message", "content": "Idempotent", "client_message_id": "repeat"}
        socket = FakeWebSocket([json.dumps(event), json.dumps(event)])
        socket.headers = {"sec-websocket-protocol": f"signal-chat, bearer.{self.alice_token}"}
        run_immediate(self.message_api.chat_socket(socket, self.conversation_id))
        message_events = [item for item in socket.sent if item["type"] == "message"]
        unread_events = [item for item in socket.sent if item["type"] == "conversation:unread_updated"]
        self.assertEqual(message_events[0], message_events[1])
        self.assertEqual(len(unread_events), 2)
        self.assertEqual(self.count_messages(), 1)

    def test_invalid_payloads_are_rejected_without_saving(self):
        socket = FakeWebSocket()
        payloads = (
                "not-json",
                {"type": "message", "content": "  ", "client_message_id": "empty"},
                {"type": "message", "content": "hi", "client_message_id": ""},
                {"type": "message", "content": "x" * 10001, "client_message_id": "long"},
        )
        socket.payloads = [json.dumps(payload) if isinstance(payload, dict) else payload for payload in payloads]
        socket.headers = {"sec-websocket-protocol": f"signal-chat, bearer.{self.alice_token}"}
        run_immediate(self.message_api.chat_socket(socket, self.conversation_id))
        self.assertEqual([event["type"] for event in socket.sent], ["error"] * 4)
        self.assertEqual(self.count_messages(), 0)

    def test_messages_do_not_broadcast_to_an_unrelated_conversation(self):
        unrelated = FakeWebSocket()
        run_immediate(self.message_api.manager.connect(self.other_id, unrelated))
        sender = FakeWebSocket([json.dumps({"type": "message", "content": "private", "client_message_id": "private"})])
        sender.headers = {"sec-websocket-protocol": f"signal-chat, bearer.{self.alice_token}"}
        run_immediate(self.message_api.chat_socket(sender, self.conversation_id))
        self.assertEqual(unrelated.sent, [])
        self.assertEqual(sender.sent[0]["data"]["content"], "private")
        self.assertNotIn(self.conversation_id, self.message_api.manager.active)
        self.assertIn(self.other_id, self.message_api.manager.active)

    def test_history_paginates_in_chronological_order_and_checks_membership(self):
        socket = FakeWebSocket()
        async def send_three():
            await self.message_api.manager.connect(self.conversation_id, socket)
            for index in range(3):
                socket.payloads = [json.dumps({"type": "message", "content": f"m{index}", "client_message_id": str(index)})]
                sender = FakeWebSocket(socket.payloads)
                sender.headers = {"sec-websocket-protocol": f"signal-chat, bearer.{self.alice_token}"}
                await self.message_api.chat_socket(sender, self.conversation_id)
        run_immediate(send_three())
        with self.SessionLocal() as session:
            alice = session.get(self.User, self.alice_id)
            page = self.message_api.get_messages(self.conversation_id, 2, 0, alice, session)
            self.assertEqual([item["content"] for item in page["messages"]], ["m1", "m2"])
            self.assertTrue(page["has_more"])
            outsider = session.get(self.User, self.outsider_id)
            with self.assertRaises(HTTPException) as denied:
                self.message_api.get_messages(self.conversation_id, 50, 0, outsider, session)
            self.assertEqual(denied.exception.status_code, 404)

    def test_disconnect_cleans_up_connection_manager(self):
        socket = FakeWebSocket()
        async def connect_then_disconnect():
            await self.message_api.manager.connect(self.conversation_id, socket)
            self.assertEqual(len(self.message_api.manager.active[self.conversation_id]), 1)
            self.message_api.manager.disconnect(self.conversation_id, socket)
        run_immediate(connect_then_disconnect())
        self.assertNotIn(self.conversation_id, self.message_api.manager.active)


if __name__ == "__main__":
    unittest.main()
