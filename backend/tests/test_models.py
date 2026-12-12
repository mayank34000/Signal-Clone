import importlib
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import create_engine, event
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker


class UserAndContactModelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary_directory = tempfile.TemporaryDirectory()
        cls.database = importlib.import_module("app.core.database")
        from app.models import (
            Contact,
            Conversation,
            ConversationMember,
            Message,
            MessageReceipt,
            Reaction,
            User,
        )

        cls.Contact = Contact
        cls.Conversation = Conversation
        cls.ConversationMember = ConversationMember
        cls.Message = Message
        cls.MessageReceipt = MessageReceipt
        cls.Reaction = Reaction
        cls.User = User
        database_path = Path(cls.temporary_directory.name) / "test.db"
        cls.engine = create_engine(
            f"sqlite:///{database_path.as_posix()}",
            connect_args={"check_same_thread": False},
        )

        @event.listens_for(cls.engine, "connect")
        def enable_foreign_keys(connection, _):
            cursor = connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

        cls.SessionLocal = sessionmaker(autoflush=False, autocommit=False, bind=cls.engine)
        cls.database.Base.metadata.create_all(bind=cls.engine)

    @classmethod
    def tearDownClass(cls):
        cls.database.Base.metadata.drop_all(bind=cls.engine)
        cls.engine.dispose()
        cls.temporary_directory.cleanup()

    def setUp(self):
        self.session = self.SessionLocal()

    def tearDown(self):
        self.session.rollback()
        self.session.close()
        self.database.Base.metadata.drop_all(bind=self.engine)
        self.database.Base.metadata.create_all(bind=self.engine)

    def create_user(self, username, phone_number=None):
        user = self.User(
            username=username,
            phone_number=phone_number,
            display_name=username.title(),
            password_hash="stored-hash",
        )
        self.session.add(user)
        self.session.commit()
        return user

    def create_conversation(self, creator, conversation_type="direct", group_name=None):
        conversation = self.Conversation(
            conversation_type=conversation_type,
            group_name=group_name,
            creator=creator,
        )
        self.session.add(conversation)
        self.session.commit()
        return conversation

    def create_message_and_recipient(self):
        sender = self.create_user("alice")
        recipient = self.create_user("bob")
        conversation = self.create_conversation(sender)
        message = self.Message(
            conversation=conversation,
            sender=sender,
            content="Hello",
        )
        self.session.add(message)
        self.session.commit()
        return message, recipient

    def test_user_creation_and_optional_phone_number(self):
        user = self.create_user("alice")
        another_user = self.create_user("bob")

        self.assertIsNotNone(user.id)
        self.assertIsNone(user.phone_number)
        self.assertIsNone(another_user.phone_number)
        self.assertIsNotNone(user.created_at)

    def test_username_must_be_unique(self):
        self.create_user("alice")
        self.session.add(
            self.User(
                username="alice",
                display_name="Another Alice",
                password_hash="stored-hash",
            )
        )

        with self.assertRaises(IntegrityError):
            self.session.commit()

    def test_phone_number_must_be_unique(self):
        self.create_user("alice", "+15550000001")
        self.session.add(
            self.User(
                username="bob",
                phone_number="+15550000001",
                display_name="Bob",
                password_hash="stored-hash",
            )
        )

        with self.assertRaises(IntegrityError):
            self.session.commit()

    def test_contact_creation_and_relationships(self):
        owner = self.create_user("alice")
        contact_user = self.create_user("bob")
        contact = self.Contact(owner=owner, contact_user=contact_user)
        self.session.add(contact)
        self.session.commit()

        self.assertIsNotNone(contact.id)
        self.assertEqual(contact.owner.username, "alice")
        self.assertEqual(contact.contact_user.username, "bob")

    def test_duplicate_contact_is_rejected(self):
        owner = self.create_user("alice")
        contact_user = self.create_user("bob")
        self.session.add_all(
            [
                self.Contact(owner=owner, contact_user=contact_user),
                self.Contact(owner=owner, contact_user=contact_user),
            ]
        )

        with self.assertRaises(IntegrityError):
            self.session.commit()

    def test_self_contact_is_rejected(self):
        user = self.create_user("alice")
        self.session.add(self.Contact(owner=user, contact_user=user))

        with self.assertRaises(IntegrityError):
            self.session.commit()

    def test_foreign_keys_are_enforced(self):
        user = self.create_user("alice")
        self.session.add(
            self.Contact(owner_id=user.id, contact_user_id=user.id + 1000)
        )

        with self.assertRaises(IntegrityError):
            self.session.commit()

    def test_direct_and_group_conversations_can_be_created(self):
        creator = self.create_user("alice")

        direct = self.create_conversation(creator)
        group = self.create_conversation(creator, "group", "Friends")

        self.assertEqual(direct.conversation_type, "direct")
        self.assertIsNone(direct.group_name)
        self.assertEqual(group.conversation_type, "group")
        self.assertEqual(group.group_name, "Friends")
        self.assertEqual(group.creator.username, "alice")
        self.assertIsNotNone(group.updated_at)

    def test_invalid_conversation_type_is_rejected(self):
        creator = self.create_user("alice")
        self.session.add(
            self.Conversation(
                conversation_type="channel",
                creator=creator,
            )
        )

        with self.assertRaises(IntegrityError):
            self.session.commit()

    def test_direct_conversation_cannot_have_group_name(self):
        creator = self.create_user("alice")
        self.session.add(
            self.Conversation(
                conversation_type="direct",
                group_name="Not a group",
                creator=creator,
            )
        )

        with self.assertRaises(IntegrityError):
            self.session.commit()

    def test_conversation_membership_is_unique(self):
        creator = self.create_user("alice")
        member = self.create_user("bob")
        conversation = self.create_conversation(creator, "group", "Friends")
        membership = self.ConversationMember(
            conversation=conversation,
            user=member,
            role="member",
        )
        self.session.add(membership)
        self.session.commit()

        self.assertEqual(membership.conversation.id, conversation.id)
        self.assertEqual(membership.user.username, "bob")

        self.session.add(
            self.ConversationMember(
                conversation_id=conversation.id,
                user_id=member.id,
            )
        )
        with self.assertRaises(IntegrityError):
            self.session.commit()

    def test_message_creation_and_relationships(self):
        sender = self.create_user("alice")
        conversation = self.create_conversation(sender)
        message = self.Message(conversation=conversation, sender=sender, content="Hello")
        self.session.add(message)
        self.session.commit()

        self.assertEqual(message.conversation.id, conversation.id)
        self.assertEqual(message.sender.username, "alice")
        self.assertEqual(message.message_type, "text")

    def test_text_message_cannot_have_empty_content(self):
        sender = self.create_user("alice")
        conversation = self.create_conversation(sender)
        self.session.add(
            self.Message(
                conversation=conversation,
                sender=sender,
                content="",
            )
        )

        with self.assertRaises(IntegrityError):
            self.session.commit()

    def test_message_rejects_missing_conversation_or_sender(self):
        sender = self.create_user("alice")
        conversation = self.create_conversation(sender)

        invalid_messages = [
            self.Message(
                conversation_id=conversation.id + 1000,
                sender_id=sender.id,
                content="Missing conversation",
            ),
            self.Message(
                conversation_id=conversation.id,
                sender_id=sender.id + 1000,
                content="Missing sender",
            ),
        ]

        for message in invalid_messages:
            with self.subTest(message=message.content):
                self.session.add(message)
                with self.assertRaises(IntegrityError):
                    self.session.commit()
                self.session.rollback()

    def test_group_message_can_have_multiple_receipts(self):
        sender = self.create_user("alice")
        first_recipient = self.create_user("bob")
        second_recipient = self.create_user("cara")
        conversation = self.create_conversation(sender, "group", "Friends")
        message = self.Message(
            conversation=conversation,
            sender=sender,
            content="Hello, group",
        )
        self.session.add(message)
        self.session.flush()

        now = datetime.now(timezone.utc)
        self.session.add_all(
            [
                self.MessageReceipt(
                    message=message,
                    recipient=first_recipient,
                    status="delivered",
                    delivered_at=now,
                ),
                self.MessageReceipt(
                    message=message,
                    recipient=second_recipient,
                    status="read",
                    delivered_at=now,
                    read_at=now,
                ),
            ]
        )
        self.session.commit()

        self.assertEqual(len(message.receipts), 2)
        self.assertEqual(
            {receipt.status for receipt in message.receipts},
            {"delivered", "read"},
        )

    def test_duplicate_message_receipt_is_rejected(self):
        sender = self.create_user("alice")
        recipient = self.create_user("bob")
        conversation = self.create_conversation(sender)
        message = self.Message(
            conversation=conversation,
            sender=sender,
            content="Hello",
        )
        self.session.add(message)
        self.session.flush()
        self.session.add_all(
            [
                self.MessageReceipt(message=message, recipient=recipient),
                self.MessageReceipt(message=message, recipient=recipient),
            ]
        )

        with self.assertRaises(IntegrityError):
            self.session.commit()

    def test_message_receipt_status_is_validated(self):
        sender = self.create_user("alice")
        recipient = self.create_user("bob")
        conversation = self.create_conversation(sender)
        message = self.Message(
            conversation=conversation,
            sender=sender,
            content="Hello",
        )
        self.session.add(message)
        self.session.flush()
        self.session.add(
            self.MessageReceipt(
                message=message,
                recipient=recipient,
                status="opened",
            )
        )

        with self.assertRaises(IntegrityError):
            self.session.commit()

    def test_read_receipt_requires_read_timestamp(self):
        message, recipient = self.create_message_and_recipient()
        self.session.add(
            self.MessageReceipt(
                message=message,
                recipient=recipient,
                status="read",
                delivered_at=datetime.now(timezone.utc),
            )
        )

        with self.assertRaises(IntegrityError):
            self.session.commit()

    def test_delivered_receipt_requires_delivery_timestamp(self):
        message, recipient = self.create_message_and_recipient()
        self.session.add(
            self.MessageReceipt(
                message=message,
                recipient=recipient,
                status="delivered",
            )
        )

        with self.assertRaises(IntegrityError):
            self.session.commit()

    def test_sent_receipt_cannot_have_delivery_timestamp(self):
        message, recipient = self.create_message_and_recipient()
        self.session.add(
            self.MessageReceipt(
                message=message,
                recipient=recipient,
                status="sent",
                delivered_at=datetime.now(timezone.utc),
            )
        )

        with self.assertRaises(IntegrityError):
            self.session.commit()

    def test_reactions_allow_one_value_per_user_and_prevent_duplicates(self):
        sender = self.create_user("alice")
        another_user = self.create_user("bob")
        conversation = self.create_conversation(sender)
        message = self.Message(
            conversation=conversation,
            sender=sender,
            content="Hello",
        )
        self.session.add(message)
        self.session.flush()
        self.session.add_all(
            [
                self.Reaction(message=message, user=sender, emoji="🔥"),
                self.Reaction(message=message, user=another_user, emoji="🔥"),
            ]
        )
        self.session.commit()

        self.assertEqual(len(message.reactions), 2)
        own_reaction = next(reaction for reaction in message.reactions if reaction.user_id == sender.id)
        own_reaction.emoji = "💙"
        self.session.commit()

        self.session.add(
            self.Reaction(message=message, user=sender, emoji="🔥")
        )
        with self.assertRaises(IntegrityError):
            self.session.commit()


if __name__ == "__main__":
    unittest.main()
