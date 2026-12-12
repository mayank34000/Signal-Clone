import base64
import importlib
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import jwt
from fastapi import HTTPException
from sqlalchemy import create_engine, event, func, select
from sqlalchemy.orm import sessionmaker

from app.core.security import create_access_token


class MessageActivityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.secret_patch = patch.dict(os.environ, {"JWT_SECRET_KEY": "test-only-secret-key-for-jwt-signing-32bytes"})
        cls.secret_patch.start()
        cls.database = importlib.import_module("app.core.database")
        cls.models = importlib.import_module("app.models")
        cls.api = importlib.import_module("app.api.messages")
        cls.realtime = importlib.import_module("app.core.realtime")
        cls.engine = create_engine(f"sqlite:///{(Path(cls.temp.name) / 'activity.db').as_posix()}",
                                   connect_args={"check_same_thread": False})
        @event.listens_for(cls.engine, "connect")
        def enable_foreign_keys(connection, _):
            connection.execute("PRAGMA foreign_keys=ON")
        cls.database.Base.metadata.create_all(cls.engine)
        cls.Session = sessionmaker(autoflush=False, autocommit=False, bind=cls.engine)

    @classmethod
    def tearDownClass(cls):
        cls.engine.dispose()
        cls.temp.cleanup()
        cls.secret_patch.stop()

    def setUp(self):
        self.api.manager.active.clear()
        self.api.manager.inboxes.clear()
        self.api.manager.inbox_socket_users.clear()
        with self.Session() as db:
            for table in reversed(self.database.Base.metadata.sorted_tables):
                db.execute(table.delete())
            alice = self.models.User(username="alice", display_name="Alice", password_hash="hash")
            bob = self.models.User(username="bob", display_name="Bob", password_hash="hash")
            outsider = self.models.User(username="eve", display_name="Eve", password_hash="hash")
            db.add_all([alice, bob, outsider]); db.flush()
            conversation = self.models.Conversation(conversation_type="direct", creator_id=alice.id)
            other = self.models.Conversation(conversation_type="direct", creator_id=outsider.id)
            db.add_all([conversation, other]); db.flush()
            db.add_all([
                self.models.ConversationMember(conversation_id=conversation.id, user_id=alice.id),
                self.models.ConversationMember(conversation_id=conversation.id, user_id=bob.id),
                self.models.ConversationMember(conversation_id=other.id, user_id=outsider.id),
            ])
            db.commit()
            self.alice = db.get(self.models.User, alice.id)
            self.bob = db.get(self.models.User, bob.id)
            self.eve = db.get(self.models.User, outsider.id)
            self.conversation_id, self.other_id = conversation.id, other.id
            self.alice_id, self.bob_id, self.eve_id = alice.id, bob.id, outsider.id

    @staticmethod
    def run_async(coroutine):
        try:
            coroutine.send(None)
        except StopIteration as completed:
            return completed.value
        raise AssertionError("The local test path unexpectedly suspended")

    def make_message(self, sender_id=None, client_id="m1", content="hello"):
        with self.Session() as db:
            user = db.get(self.models.User, sender_id or self.alice_id)
            result = self.run_async(self.api.create_message(self.conversation_id,
                {"content": content, "client_message_id": client_id}, user, db))
            return int(result["id"])

    def test_creation_is_persisted_as_sent_with_one_receipt_and_idempotent_client_id(self):
        message_id = self.make_message()
        self.make_message(client_id="m1")
        with self.Session() as db:
            receipt = db.scalar(select(self.models.MessageReceipt).where(self.models.MessageReceipt.message_id == message_id))
            self.assertEqual(receipt.status, "sent")
            self.assertIsNone(receipt.delivered_at)
            self.assertIsNone(receipt.read_at)
            self.assertEqual(db.scalar(select(func.count()).select_from(self.models.MessageReceipt)), 1)

    def test_delivery_is_recipient_only_persisted_and_idempotent(self):
        message_id = self.make_message()
        with self.Session() as db:
            bob = db.get(self.models.User, self.bob_id)
            first = self.run_async(self.api.acknowledge_delivered(self.conversation_id, message_id, bob, db))
            timestamp = first["delivered_at"]
            second = self.run_async(self.api.acknowledge_delivered(self.conversation_id, message_id, bob, db))
            self.assertEqual(second["status"], "delivered")
            self.assertEqual(second["delivered_at"], timestamp)
            self.assertTrue(timestamp)
            self.assertEqual(self.api.unread_counts(bob, db)["total_unread"], 1)

    def test_sent_delivered_read_transitions_preserve_first_timestamps(self):
        message_id = self.make_message(client_id="receipt-transition-sequence")
        with self.Session() as db:
            bob = db.get(self.models.User, self.bob_id)
            receipt = db.scalar(select(self.models.MessageReceipt).where(
                self.models.MessageReceipt.message_id == message_id,
                self.models.MessageReceipt.recipient_id == self.bob_id,
            ))
            self.assertEqual(receipt.status, "sent")
            self.assertIsNone(receipt.delivered_at)
            self.assertIsNone(receipt.read_at)

            delivered = self.run_async(self.api.acknowledge_delivered(
                self.conversation_id, message_id, bob, db,
            ))
            delivered_at = delivered["delivered_at"]
            repeated_delivery = self.run_async(self.api.acknowledge_delivered(
                self.conversation_id, message_id, bob, db,
            ))
            self.assertEqual(repeated_delivery["status"], "delivered")
            self.assertEqual(repeated_delivery["delivered_at"], delivered_at)
            self.assertIsNone(repeated_delivery["read_at"])

            self.run_async(self.api.acknowledge_read(
                self.conversation_id, self.api.ReadRequest(message_id=message_id), bob, db,
            ))
            db.refresh(receipt)
            read_at = receipt.read_at
            self.assertEqual(receipt.status, "read")
            self.assertEqual(receipt.delivered_at.isoformat(), delivered_at)
            self.assertIsNotNone(read_at)

            self.run_async(self.api.acknowledge_delivered(
                self.conversation_id, message_id, bob, db,
            ))
            self.run_async(self.api.acknowledge_read(
                self.conversation_id, self.api.ReadRequest(message_id=message_id), bob, db,
            ))
            db.refresh(receipt)
            self.assertEqual(receipt.status, "read")
            self.assertEqual(receipt.delivered_at.isoformat(), delivered_at)
            self.assertEqual(receipt.read_at, read_at)

    def test_stale_delivery_ack_cannot_regress_concurrent_read_receipt(self):
        message_id = self.make_message(client_id="concurrent-read-delivery")
        delivery_db = self.Session()
        read_db = self.Session()
        try:
            bob_for_delivery = delivery_db.get(self.models.User, self.bob_id)
            stale_receipt = delivery_db.scalar(select(self.models.MessageReceipt).where(
                self.models.MessageReceipt.message_id == message_id,
                self.models.MessageReceipt.recipient_id == self.bob_id,
            ))
            self.assertEqual(stale_receipt.status, "sent")

            bob_for_read = read_db.get(self.models.User, self.bob_id)
            self.run_async(self.api.acknowledge_read(
                self.conversation_id, self.api.ReadRequest(message_id=message_id), bob_for_read, read_db,
            ))

            result = self.run_async(self.api.acknowledge_delivered(
                self.conversation_id, message_id, bob_for_delivery, delivery_db,
            ))
            delivery_db.refresh(stale_receipt)
            self.assertEqual(result["status"], "read")
            self.assertEqual(stale_receipt.status, "read")
            self.assertIsNotNone(stale_receipt.delivered_at)
            self.assertIsNotNone(stale_receipt.read_at)
        finally:
            delivery_db.close()
            read_db.close()

    def test_read_cursor_updates_receipts_unread_count_and_cannot_regress(self):
        first = self.make_message(client_id="first")
        second = self.make_message(client_id="second")
        with self.Session() as db:
            bob = db.get(self.models.User, self.bob_id)
            self.run_async(self.api.acknowledge_delivered(self.conversation_id, first, bob, db))
            result = self.run_async(self.api.acknowledge_read(self.conversation_id,
                self.api.ReadRequest(message_id=second), bob, db))
            self.assertEqual(set(result["read_message_ids"]), {str(first), str(second)})
            receipts = db.scalars(select(self.models.MessageReceipt).order_by(self.models.MessageReceipt.message_id)).all()
            self.assertTrue(all(receipt.status == "read" and receipt.delivered_at and receipt.read_at for receipt in receipts))
            self.assertEqual(self.api.unread_counts(bob, db)["total_unread"], 0)

    def test_unauthorized_and_self_acknowledgements_are_rejected(self):
        message_id = self.make_message()
        with self.Session() as db:
            with self.assertRaises(HTTPException) as denied:
                self.run_async(self.api.acknowledge_delivered(self.conversation_id, message_id, db.get(self.models.User, self.eve_id), db))
            self.assertEqual(denied.exception.status_code, 404)
            with self.assertRaises(HTTPException) as self_ack:
                self.run_async(self.api.acknowledge_delivered(self.conversation_id, message_id, db.get(self.models.User, self.alice_id), db))
            self.assertEqual(self_ack.exception.status_code, 409)

    def test_unread_counts_exclude_outgoing_and_isolate_conversations(self):
        self.make_message(sender_id=self.alice_id, client_id="out")
        self.make_message(sender_id=self.bob_id, client_id="in")
        with self.Session() as db:
            bob = db.get(self.models.User, self.bob_id)
            alice = db.get(self.models.User, self.alice_id)
            self.assertEqual(self.api.unread_counts(alice, db)["total_unread"], 1)
            self.assertEqual(self.api.unread_counts(bob, db)["total_unread"], 1)
            self.assertEqual(self.api.unread_counts(self.eve, db)["total_unread"], 0)

    def test_incoming_direct_message_increments_recipient_but_not_sender(self):
        self.make_message(sender_id=self.alice_id, client_id="direct-incoming")
        with self.Session() as db:
            alice = db.get(self.models.User, self.alice_id)
            bob = db.get(self.models.User, self.bob_id)
            alice_counts = self.api.unread_counts(alice, db)
            bob_counts = self.api.unread_counts(bob, db)
            self.assertEqual(alice_counts["total_unread"], 0)
            self.assertEqual(bob_counts["conversations"], [{"conversation_id": str(self.conversation_id), "unread_count": 1}])

    def test_opening_conversation_clears_its_unread_count(self):
        message_id = self.make_message(sender_id=self.alice_id, client_id="open-read")
        with self.Session() as db:
            bob = db.get(self.models.User, self.bob_id)
            before = self.api.unread_counts(bob, db)
            self.assertEqual(before["total_unread"], 1)
            self.run_async(self.api.acknowledge_read(self.conversation_id,
                self.api.ReadRequest(message_id=message_id), bob, db))
            after = self.api.unread_counts(bob, db)
            self.assertEqual(after["total_unread"], 0)
            self.assertEqual(after["conversations"], [])

    def test_reading_one_conversation_does_not_clear_another(self):
        with self.Session() as db:
            other = self.models.Conversation(conversation_type="direct", creator_id=self.alice_id)
            db.add(other)
            db.flush()
            db.add_all([
                self.models.ConversationMember(conversation_id=other.id, user_id=self.alice_id),
                self.models.ConversationMember(conversation_id=other.id, user_id=self.bob_id),
            ])
            db.commit()
            other_id = other.id
        first_id = self.make_message(sender_id=self.alice_id, client_id="first-conversation")
        with self.Session() as db:
            bob = db.get(self.models.User, self.bob_id)
            self.run_async(self.api.create_message(other_id,
                {"content": "other", "client_message_id": "second-conversation"},
                db.get(self.models.User, self.alice_id), db))
            self.run_async(self.api.acknowledge_read(self.conversation_id,
                self.api.ReadRequest(message_id=first_id), bob, db))
            counts = self.api.unread_counts(bob, db)
            self.assertEqual(counts["conversations"], [{"conversation_id": str(other_id), "unread_count": 1}])

    def test_multiple_incoming_messages_increment_exactly_once_each(self):
        for index in range(3):
            self.make_message(sender_id=self.alice_id, client_id=f"multiple-{index}")
        # An HTTP retry with the same idempotency key must not add another unread message.
        self.make_message(sender_id=self.alice_id, client_id="multiple-0")
        with self.Session() as db:
            bob = db.get(self.models.User, self.bob_id)
            counts = self.api.unread_counts(bob, db)
            self.assertEqual(counts["total_unread"], 3)
            self.assertEqual(counts["conversations"][0]["unread_count"], 3)

    def test_group_unread_counts_are_independent_for_each_member(self):
        with self.Session() as db:
            group = self.models.Conversation(conversation_type="group", group_name="group", creator_id=self.alice_id)
            db.add(group)
            db.flush()
            db.add_all([
                self.models.ConversationMember(conversation_id=group.id, user_id=self.alice_id, role="admin"),
                self.models.ConversationMember(conversation_id=group.id, user_id=self.bob_id),
                self.models.ConversationMember(conversation_id=group.id, user_id=self.eve_id),
            ])
            db.commit()
            group_id = group.id
        with self.Session() as db:
            alice = db.get(self.models.User, self.alice_id)
            self.run_async(self.api.create_message(group_id,
                {"content": "group hello", "client_message_id": "group-unread"}, alice, db))
        with self.Session() as db:
            bob = db.get(self.models.User, self.bob_id)
            eve = db.get(self.models.User, self.eve_id)
            alice = db.get(self.models.User, self.alice_id)
            self.assertEqual(self.api.unread_counts(bob, db)["total_unread"], 1)
            self.assertEqual(self.api.unread_counts(eve, db)["total_unread"], 1)
            self.assertEqual(self.api.unread_counts(alice, db)["total_unread"], 0)
            message_id = db.scalar(select(self.models.Message.id).where(
                self.models.Message.conversation_id == group_id))
            self.run_async(self.api.acknowledge_read(group_id,
                self.api.ReadRequest(message_id=message_id), bob, db))
            self.assertEqual(self.api.unread_counts(bob, db)["total_unread"], 0)
            self.assertEqual(self.api.unread_counts(eve, db)["total_unread"], 1)

    def test_unread_realtime_updates_include_each_members_own_count(self):
        published = []
        async def capture(user_id, event):
            published.append((user_id, event))
        with patch.object(self.api, "publish_user_event", capture):
            self.make_message(sender_id=self.alice_id, client_id="inbox-unread")
        updates = {user_id: event["data"] for user_id, event in published
                   if event["type"] == "conversation:unread_updated"}
        self.assertEqual(updates[self.alice_id], {"conversation_id": str(self.conversation_id), "unread_count": 0})
        self.assertEqual(updates[self.bob_id], {"conversation_id": str(self.conversation_id), "unread_count": 1})

    def test_local_inbox_delivers_unread_update_only_to_its_recipient(self):
        class CaptureSocket:
            def __init__(self): self.events = []
            async def accept(self, subprotocol=None): pass
            async def send_json(self, event): self.events.append(event)

        alice_socket, bob_socket = CaptureSocket(), CaptureSocket()
        self.run_async(self.api.manager.connect_inbox(self.alice_id, alice_socket))
        self.run_async(self.api.manager.connect_inbox(self.bob_id, bob_socket))
        message_id = self.make_message(sender_id=self.alice_id, client_id="targeted-local-inbox")
        alice_unread = next(event for event in alice_socket.events if event["type"] == "conversation:unread_updated")
        bob_unread = next(event for event in bob_socket.events if event["type"] == "conversation:unread_updated")
        self.assertEqual(alice_unread["data"]["unread_count"], 0)
        self.assertEqual(bob_unread["data"], {
            "conversation_id": str(self.conversation_id), "unread_count": 1,
        })
        bob_preview = next(event for event in bob_socket.events if event["type"] == "conversation:preview_updated")
        self.assertEqual(bob_preview["data"]["id"], str(message_id))
        with self.Session() as db:
            bob = db.get(self.models.User, self.bob_id)
            self.run_async(self.api.acknowledge_read(self.conversation_id,
                self.api.ReadRequest(message_id=message_id), bob, db))
        bob_unread_events = [event for event in bob_socket.events if event["type"] == "conversation:unread_updated"]
        self.assertEqual(bob_unread_events[-1]["data"]["unread_count"], 0)

    def test_refetch_returns_authoritative_unread_counts_after_read(self):
        message_id = self.make_message(sender_id=self.alice_id, client_id="refresh-unread")
        with self.Session() as db:
            bob = db.get(self.models.User, self.bob_id)
            fetched = self.api.unread_counts(bob, db)
            self.assertEqual(fetched["total_unread"], 1)
            self.assertEqual(fetched["conversations"][0]["conversation_id"], str(self.conversation_id))
            self.run_async(self.api.acknowledge_read(self.conversation_id,
                self.api.ReadRequest(message_id=message_id), bob, db))
            refreshed = self.api.unread_counts(bob, db)
            self.assertEqual(refreshed["total_unread"], 0)
            self.assertEqual(refreshed["conversations"], [])

    def test_typing_is_ephemeral_scoped_and_requires_membership(self):
        class CaptureSocket:
            def __init__(self): self.events = []
            async def send_json(self, event): self.events.append(event)

        socket = CaptureSocket()
        self.api.manager.active[self.conversation_id] = {socket}
        with self.Session() as db:
            bob = db.get(self.models.User, self.bob_id)
            self.run_async(self.api.typing_activity(self.conversation_id, self.api.TypingRequest(active=True), bob, db))
            throttled = self.run_async(self.api.typing_activity(self.conversation_id, self.api.TypingRequest(active=True), bob, db))
            self.assertTrue(throttled["throttled"])
            self.run_async(self.api.typing_activity(self.conversation_id, self.api.TypingRequest(active=False), bob, db))
            self.assertEqual([event["type"] for event in socket.events], ["typing:start", "typing:stop"])
            self.assertEqual(db.scalar(select(func.count()).select_from(self.models.Message)), 0)
            self.assertEqual(self.api.manager.active.get(self.other_id), None)
            with self.assertRaises(HTTPException):
                self.run_async(self.api.typing_activity(self.other_id, self.api.TypingRequest(active=True), bob, db))

    def test_ably_token_is_short_lived_and_channel_subscribe_only(self):
        secret = base64.b64encode(b"unit-test-ably-secret-for-hmac-tests").decode()
        with patch.dict(os.environ, {"ABLY_API_KEY": f"app.key:{secret}", "REALTIME_PROVIDER": "ably"}):
            token = self.realtime.issue_channel_token(self.bob_id, self.conversation_id)
            claims = jwt.decode(token, b"unit-test-ably-secret-for-hmac-tests", algorithms=["HS256"], options={"verify_exp": False})
            self.assertEqual(claims["x-ably-clientId"], str(self.bob_id))
            self.assertEqual(json.loads(claims["x-ably-capability"]), {
                f"user:{self.bob_id}:inbox": ["subscribe"],
                f"conversation:{self.conversation_id}": ["subscribe"],
                f"conversation:{self.conversation_id}:activity": ["subscribe"],
            })
            self.assertLessEqual(claims["exp"] - claims["iat"], 3600)
            with self.Session() as db:
                self.assertEqual(self.api.realtime_token(self.conversation_id, db.get(self.models.User, self.bob_id), db)["token"], token)
                with self.assertRaises(HTTPException):
                    self.api.realtime_token(self.other_id, db.get(self.models.User, self.bob_id), db)

    def test_vercel_realtime_token_reports_missing_ably_configuration(self):
        with patch.dict(os.environ, {"VERCEL": "1", "REALTIME_PROVIDER": "local"}):
            with self.Session() as db:
                bob = db.get(self.models.User, self.bob_id)
                with self.assertRaises(HTTPException) as error:
                    self.api.realtime_inbox_token(bob, db)
        self.assertEqual(error.exception.status_code, 503)
        self.assertIn("REALTIME_PROVIDER=ably", error.exception.detail)

    def test_publication_is_requested_only_after_database_commit(self):
        observations = []
        async def verify_publish(conversation_id, event, **kwargs):
            with self.Session() as db:
                observations.append((db.scalar(select(func.count()).select_from(self.models.Message)), event["type"]))
        with patch.object(self.api, "publish_event", verify_publish):
            self.make_message(client_id="publish")
        self.assertEqual(observations, [(1, "message:new"), (1, "conversation:unread_updated")])

    def test_receipt_migration_backfills_without_changing_message_ids_and_is_idempotent(self):
        message_id = self.make_message(client_id="preserve-me")
        from app.db_setup import upgrade_database

        with self.engine.begin() as connection:
            connection.exec_driver_sql("DROP TABLE message_receipts")
        upgrade_database(self.engine)
        upgrade_database(self.engine)
        with self.Session() as db:
            self.assertIsNotNone(db.get(self.models.Message, message_id))
            receipt = db.scalar(select(self.models.MessageReceipt).where(self.models.MessageReceipt.message_id == message_id))
            self.assertEqual(receipt.recipient_id, self.bob_id)
            self.assertEqual(receipt.status, "sent")
            self.assertEqual(db.scalar(select(func.count()).select_from(self.models.MessageReceipt)), 1)


if __name__ == "__main__":
    unittest.main()
