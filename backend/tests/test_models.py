import importlib
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from sqlalchemy.exc import IntegrityError


class UserAndContactModelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary_directory = tempfile.TemporaryDirectory()
        database_path = Path(cls.temporary_directory.name) / "test.db"
        database_url = f"sqlite:///{database_path.as_posix()}"
        cls.database_environment = patch.dict(
            os.environ,
            {"DATABASE_URL": database_url},
        )
        cls.database_environment.start()

        cls.database = importlib.import_module("app.core.database")
        cls.database = importlib.reload(cls.database)
        from app.models import Contact, User

        cls.Contact = Contact
        cls.User = User
        cls.database.Base.metadata.create_all(bind=cls.database.engine)

    @classmethod
    def tearDownClass(cls):
        cls.database.Base.metadata.drop_all(bind=cls.database.engine)
        cls.database.engine.dispose()
        cls.database_environment.stop()
        cls.temporary_directory.cleanup()

    def setUp(self):
        self.session = self.database.SessionLocal()

    def tearDown(self):
        self.session.rollback()
        self.session.close()
        self.database.Base.metadata.drop_all(bind=self.database.engine)
        self.database.Base.metadata.create_all(bind=self.database.engine)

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


if __name__ == "__main__":
    unittest.main()
