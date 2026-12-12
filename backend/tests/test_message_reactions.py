import importlib
import tempfile
import unittest
from pathlib import Path

from fastapi import HTTPException
from sqlalchemy import create_engine, event, func, select
from sqlalchemy.orm import sessionmaker


class MessageReactionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.database = importlib.import_module("app.core.database")
        cls.models = importlib.import_module("app.models")
        cls.api = importlib.import_module("app.api.messages")
        cls.engine = create_engine(
            f"sqlite:///{(Path(cls.temp.name) / 'reactions.db').as_posix()}",
            connect_args={"check_same_thread": False},
        )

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
        self.api.manager.active.clear()
        with self.Session() as db:
            for table in reversed(self.database.Base.metadata.sorted_tables):
                db.execute(table.delete())
            alice = self.models.User(username="alice", display_name="Alice", password_hash="hash")
            bob = self.models.User(username="bob", display_name="Bob", password_hash="hash")
            cara = self.models.User(username="cara", display_name="Cara", password_hash="hash")
            outsider = self.models.User(username="outsider", display_name="Outsider", password_hash="hash")
            db.add_all([alice, bob, cara, outsider])
            db.flush()
            direct = self.models.Conversation(conversation_type="direct", creator_id=alice.id)
            group = self.models.Conversation(conversation_type="group", group_name="Group", creator_id=alice.id)
            db.add_all([direct, group])
            db.flush()
            db.add_all([
                self.models.ConversationMember(conversation_id=direct.id, user_id=alice.id),
                self.models.ConversationMember(conversation_id=direct.id, user_id=bob.id),
                self.models.ConversationMember(conversation_id=group.id, user_id=alice.id),
                self.models.ConversationMember(conversation_id=group.id, user_id=bob.id),
                self.models.ConversationMember(conversation_id=group.id, user_id=cara.id),
            ])
            direct_message = self.models.Message(conversation_id=direct.id, sender_id=alice.id, content="Direct")
            group_message = self.models.Message(conversation_id=group.id, sender_id=alice.id, content="Group")
            db.add_all([direct_message, group_message])
            db.commit()
            self.alice_id, self.bob_id, self.cara_id, self.outsider_id = alice.id, bob.id, cara.id, outsider.id
            self.direct_id, self.group_id = direct.id, group.id
            self.direct_message_id, self.group_message_id = direct_message.id, group_message.id

    @staticmethod
    def run_async(coroutine):
        try:
            coroutine.send(None)
        except StopIteration as completed:
            return completed.value
        raise AssertionError("The local realtime test unexpectedly suspended")

    def user(self, user_id):
        with self.Session() as db:
            return db.get(self.models.User, user_id)

    def add(self, conversation_id, message_id, user_id, emoji):
        with self.Session() as db:
            return self.run_async(self.api.set_message_reaction(
                conversation_id, message_id,
                self.api.ReactionCreateRequest(emoji=emoji),
                self.user(user_id), db,
            ))

    def remove(self, conversation_id, message_id, user_id):
        with self.Session() as db:
            return self.run_async(self.api.remove_message_reaction(
                conversation_id, message_id, self.user(user_id), db,
            ))

    def test_direct_reaction_history_is_persistent_and_marks_current_users_choice(self):
        response = self.add(self.direct_id, self.direct_message_id, self.bob_id, "👍")
        self.assertEqual(response.my_reaction, "👍")
        with self.Session() as db:
            history = self.api.get_messages(self.direct_id, 50, 0, self.user(self.bob_id), db)
        self.assertEqual(history["messages"][0]["reactions"], [
            {"emoji": "👍", "count": 1, "reacted_by_me": True},
        ])
        with self.Session() as db:
            refreshed = self.api.get_messages(self.direct_id, 50, 0, self.user(self.alice_id), db)
        self.assertEqual(refreshed["messages"][0]["reactions"][0]["count"], 1)
        self.assertFalse(refreshed["messages"][0]["reactions"][0]["reacted_by_me"])

    def test_group_reactions_are_counted_independently_for_each_member(self):
        self.add(self.group_id, self.group_message_id, self.bob_id, "❤️")
        self.add(self.group_id, self.group_message_id, self.cara_id, "😂")
        self.add(self.group_id, self.group_message_id, self.alice_id, "❤️")
        with self.Session() as db:
            history = self.api.get_messages(self.group_id, 50, 0, self.user(self.bob_id), db)
        self.assertEqual(history["messages"][0]["reactions"], [
            {"emoji": "❤️", "count": 2, "reacted_by_me": True},
            {"emoji": "😂", "count": 1, "reacted_by_me": False},
        ])

    def test_nonmember_and_wrong_conversation_message_are_rejected(self):
        with self.Session() as db:
            with self.assertRaises(HTTPException) as denied:
                self.run_async(self.api.set_message_reaction(
                    self.direct_id, self.direct_message_id,
                    self.api.ReactionCreateRequest(emoji="👍"), self.user(self.outsider_id), db,
                ))
            self.assertEqual(denied.exception.status_code, 404)
        with self.Session() as db:
            with self.assertRaises(HTTPException) as mismatch:
                self.run_async(self.api.set_message_reaction(
                    self.direct_id, self.group_message_id,
                    self.api.ReactionCreateRequest(emoji="👍"), self.user(self.bob_id), db,
                ))
            self.assertEqual(mismatch.exception.status_code, 404)

    def test_duplicate_request_is_idempotent_change_and_remove_are_own_only(self):
        self.add(self.direct_id, self.direct_message_id, self.bob_id, "👍")
        self.add(self.direct_id, self.direct_message_id, self.bob_id, "👍")
        self.add(self.direct_id, self.direct_message_id, self.alice_id, "❤️")
        changed = self.add(self.direct_id, self.direct_message_id, self.bob_id, "😂")
        self.assertEqual(changed.my_reaction, "😂")
        with self.Session() as db:
            self.assertEqual(db.scalar(select(func.count()).select_from(self.models.Reaction)), 2)
        self.remove(self.direct_id, self.direct_message_id, self.bob_id)
        with self.Session() as db:
            remaining = db.scalars(select(self.models.Reaction)).all()
            self.assertEqual([(row.user_id, row.emoji) for row in remaining], [(self.alice_id, "❤️")])

    def test_member_cannot_remove_another_members_reaction_and_outsider_cannot_react(self):
        self.add(self.direct_id, self.direct_message_id, self.alice_id, "❤️")
        self.remove(self.direct_id, self.direct_message_id, self.bob_id)
        with self.Session() as db:
            reaction = db.scalar(select(self.models.Reaction))
            self.assertEqual((reaction.user_id, reaction.emoji), (self.alice_id, "❤️"))
        with self.Session() as db:
            with self.assertRaises(HTTPException) as denied:
                self.run_async(self.api.remove_message_reaction(
                    self.direct_id, self.direct_message_id, self.user(self.outsider_id), db,
                ))
            self.assertEqual(denied.exception.status_code, 404)

    def test_realtime_broadcast_observes_committed_reaction_for_conversation_sockets(self):
        observed = []

        class FakeSocket:
            async def send_json(inner_self, payload):
                with self.Session() as fresh_session:
                    stored = fresh_session.scalar(select(self.models.Reaction).where(
                        self.models.Reaction.message_id == self.direct_message_id,
                        self.models.Reaction.user_id == self.bob_id,
                    ))
                    observed.append((payload["type"], stored.emoji if stored else None))

        socket_a, socket_b = FakeSocket(), FakeSocket()
        self.api.manager.active[self.direct_id] = {socket_a, socket_b}
        self.add(self.direct_id, self.direct_message_id, self.bob_id, "🙏")
        self.remove(self.direct_id, self.direct_message_id, self.bob_id)
        self.assertEqual(observed, [
            ("message:reaction_added", "🙏"),
            ("message:reaction_added", "🙏"),
            ("message:reaction_removed", None),
            ("message:reaction_removed", None),
        ])

    def test_group_reaction_is_broadcast_to_all_connected_members(self):
        observed = []

        class FakeSocket:
            async def send_json(inner_self, payload):
                observed.append(payload["type"])

        self.api.manager.active[self.group_id] = {FakeSocket(), FakeSocket(), FakeSocket()}
        self.add(self.group_id, self.group_message_id, self.cara_id, "😂")
        self.assertEqual(observed, ["message:reaction_added"] * 3)


if __name__ == "__main__":
    unittest.main()
