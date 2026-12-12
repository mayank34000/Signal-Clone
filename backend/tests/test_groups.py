import importlib
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi import HTTPException
from sqlalchemy import create_engine, event, func, select
from sqlalchemy.orm import sessionmaker


class GroupApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.database = importlib.import_module("app.core.database")
        cls.models = importlib.import_module("app.models")
        cls.api = importlib.import_module("app.api.groups")
        cls.messages = importlib.import_module("app.api.messages")
        cls.engine = create_engine(f"sqlite:///{(Path(cls.temp.name) / 'groups.db').as_posix()}",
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

    def setUp(self):
        with self.Session() as db:
            for table in reversed(self.database.Base.metadata.sorted_tables):
                db.execute(table.delete())
            self.alice = self.models.User(username="alice", display_name="Alice", password_hash="hash")
            self.bob = self.models.User(username="bob", display_name="Bob", password_hash="hash")
            self.charlie = self.models.User(username="charlie", display_name="Charlie", password_hash="hash")
            self.eve = self.models.User(username="eve", display_name="Eve", password_hash="hash")
            db.add_all([self.alice, self.bob, self.charlie, self.eve]); db.flush()
            self.ids = {user.username: user.id for user in (self.alice, self.bob, self.charlie, self.eve)}
            db.add_all([
                self.models.Contact(owner_id=self.ids["alice"], contact_user_id=self.ids["bob"]),
                self.models.Contact(owner_id=self.ids["alice"], contact_user_id=self.ids["charlie"]),
            ])
            db.commit()

    @staticmethod
    def run_async(coroutine):
        try:
            coroutine.send(None)
        except StopIteration as completed:
            return completed.value
        raise AssertionError("The local group API path unexpectedly suspended")

    def user(self, db, name):
        return db.get(self.models.User, self.ids[name])

    def create(self, db, members=("bob", "charlie")):
        payload = self.api.GroupCreateRequest(name=" Project Team ", description=" Roadmap ", member_ids=[self.ids[name] for name in members])
        return self.run_async(self.api.create_group(payload, self.user(db, "alice"), db))

    def test_creation_adds_creator_as_admin_and_requested_contacts_as_members(self):
        with self.Session() as db:
            group = self.create(db)
            self.assertEqual(group.name, "Project Team")
            self.assertEqual(group.description, "Roadmap")
            self.assertEqual(group.member_count, 3)
            roles = {member.username: member.role for member in group.members}
            self.assertEqual(roles, {"alice": "admin", "bob": "member", "charlie": "member"})
            row = db.get(self.models.Conversation, group.id)
            self.assertEqual(row.conversation_type, "group")
            self.assertIsNone(row.direct_user_low_id)

    def test_invalid_and_duplicate_members_are_rejected(self):
        with self.Session() as db:
            with self.assertRaises(HTTPException) as not_contact:
                payload = self.api.GroupCreateRequest(name="x", member_ids=[self.ids["eve"]])
                self.run_async(self.api.create_group(payload, self.user(db, "alice"), db))
            self.assertEqual(not_contact.exception.status_code, 403)
            duplicate = self.api.GroupCreateRequest(name="x", member_ids=[self.ids["bob"], self.ids["bob"]])
            with self.assertRaises(HTTPException) as duplicate_error:
                self.run_async(self.api.create_group(duplicate, self.user(db, "alice"), db))
            self.assertEqual(duplicate_error.exception.status_code, 422)
            missing = self.api.GroupCreateRequest(name="x", member_ids=[999999])
            with self.assertRaises(HTTPException) as missing_error:
                self.run_async(self.api.create_group(missing, self.user(db, "alice"), db))
            self.assertEqual(missing_error.exception.status_code, 404)

    def test_admin_can_update_group_but_regular_members_cannot(self):
        with self.Session() as db:
            group = self.create(db)
            with self.assertRaises(HTTPException) as denied:
                self.run_async(self.api.patch_group(group.id, self.api.GroupPatchRequest(name="Nope"), self.user(db, "bob"), db))
            self.assertEqual(denied.exception.status_code, 403)
            updated = self.run_async(self.api.patch_group(group.id, self.api.GroupPatchRequest(name="Roadmap team", description=None), self.user(db, "alice"), db))
            self.assertEqual(updated.name, "Roadmap team")
            self.assertIsNone(updated.description)

    def test_admin_adds_only_contacts_and_duplicate_add_is_blocked(self):
        with self.Session() as db:
            group = self.create(db, ("bob",))
            with self.assertRaises(HTTPException) as denied:
                self.run_async(self.api.add_group_member(group.id, self.api.GroupAddMemberRequest(user_id=self.ids["eve"]), self.user(db, "alice"), db))
            self.assertEqual(denied.exception.status_code, 403)
            added = self.run_async(self.api.add_group_member(group.id, self.api.GroupAddMemberRequest(user_id=self.ids["charlie"]), self.user(db, "alice"), db))
            self.assertEqual(added.role, "member")
            with self.assertRaises(HTTPException) as duplicate:
                self.run_async(self.api.add_group_member(group.id, self.api.GroupAddMemberRequest(user_id=self.ids["charlie"]), self.user(db, "alice"), db))
            self.assertEqual(duplicate.exception.status_code, 409)

    def test_regular_members_cannot_add_and_can_leave_group(self):
        with self.Session() as db:
            group = self.create(db, ("bob",))
            with self.assertRaises(HTTPException) as denied:
                self.run_async(self.api.add_group_member(group.id, self.api.GroupAddMemberRequest(user_id=self.ids["charlie"]), self.user(db, "bob"), db))
            self.assertEqual(denied.exception.status_code, 403)
            self.run_async(self.api.remove_group_member(group.id, self.ids["bob"], self.user(db, "bob"), db))
            with self.assertRaises(HTTPException):
                self.api.get_group(group.id, self.user(db, "bob"), db)

    def test_last_admin_cannot_leave_and_admin_can_be_transferred_first(self):
        with self.Session() as db:
            group = self.create(db, ("bob",))
            with self.assertRaises(HTTPException) as last:
                self.run_async(self.api.remove_group_member(group.id, self.ids["alice"], self.user(db, "alice"), db))
            self.assertEqual(last.exception.status_code, 409)
            self.run_async(self.api.update_group_member_role(group.id, self.ids["bob"], self.api.GroupRoleRequest(role="admin"), self.user(db, "alice"), db))
            self.run_async(self.api.remove_group_member(group.id, self.ids["alice"], self.user(db, "alice"), db))
            self.assertEqual(db.scalar(select(func.count()).select_from(self.models.ConversationMember).where(
                self.models.ConversationMember.conversation_id == group.id,
                self.models.ConversationMember.role == "admin",
                self.models.ConversationMember.left_at.is_(None),
            )), 1)

    def test_group_messages_create_independent_receipts_and_aggregate_status(self):
        with self.Session() as db:
            group = self.create(db)
            message_api = importlib.import_module("app.api.messages")
            message = self.run_async(message_api.create_message(group.id,
                {"content": "hello group", "client_message_id": "group-1"}, self.user(db, "alice"), db))
            message_id = int(message["id"])
            receipts = db.scalars(select(self.models.MessageReceipt).where(self.models.MessageReceipt.message_id == message_id)).all()
            self.assertEqual(len(receipts), 2)
            self.assertEqual(message["receipt_summary"], {"recipient_count": 2, "delivered_count": 0, "read_count": 0})
            first = self.run_async(message_api.acknowledge_delivered(group.id, message_id, self.user(db, "bob"), db))
            self.assertEqual(first["receipt_summary"], {"recipient_count": 2, "delivered_count": 1, "read_count": 0})
            self.run_async(message_api.acknowledge_read(group.id, message_api.ReadRequest(message_id=message_id), self.user(db, "bob"), db))
            self.assertEqual(message_api._receipt_summary(db, message_id), {"recipient_count": 2, "delivered_count": 1, "read_count": 1})
            history = message_api.get_messages(group.id, 50, 0, self.user(db, "alice"), db)
            self.assertEqual(history["messages"][0]["receipt_summary"]["read_count"], 1)
            self.assertEqual(history["messages"][0]["receipt_status"], "sent")

    def test_removed_member_cannot_read_send_or_acknowledge_new_messages(self):
        with self.Session() as db:
            group = self.create(db, ("bob",))
            self.run_async(self.api.remove_group_member(group.id, self.ids["bob"], self.user(db, "alice"), db))
            with self.assertRaises(HTTPException):
                self.api.get_group(group.id, self.user(db, "bob"), db)
            with self.assertRaises(HTTPException):
                self.messages.get_messages(group.id, 50, 0, self.user(db, "bob"), db)
            message = self.run_async(self.messages.create_message(group.id, {"content": "after removal", "client_message_id": "after"}, self.user(db, "alice"), db))
            with self.assertRaises(HTTPException):
                self.run_async(self.messages.acknowledge_delivered(group.id, int(message["id"]), self.user(db, "bob"), db))

    def test_nonmember_cannot_inspect_or_send_to_group(self):
        with self.Session() as db:
            group = self.create(db, ("bob",))
            with self.assertRaises(HTTPException) as denied:
                self.api.get_group(group.id, self.user(db, "eve"), db)
            self.assertEqual(denied.exception.status_code, 404)
            with self.assertRaises(HTTPException):
                self.run_async(self.messages.create_message(group.id, {"content": "x", "client_message_id": "x"}, self.user(db, "eve"), db))


if __name__ == "__main__":
    unittest.main()
