import importlib
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.security import verify_password


class UserRegistrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary_directory = tempfile.TemporaryDirectory()
        database = importlib.import_module("app.core.database")
        cls.User = importlib.import_module("app.models").User

        database_path = Path(cls.temporary_directory.name) / "registration.db"
        database_url = f"sqlite:///{database_path.as_posix()}"
        cls.engine = create_engine(
            database_url,
            connect_args={"check_same_thread": False},
        )
        database.Base.metadata.create_all(bind=cls.engine)
        cls.SessionLocal = sessionmaker(
            autoflush=False,
            autocommit=False,
            bind=cls.engine,
        )

        from app.main import app

        cls.app = app

        def override_get_db():
            session = cls.SessionLocal()
            try:
                yield session
            finally:
                session.close()

        cls.app.dependency_overrides[database.get_db] = override_get_db
        cls.client = TestClient(cls.app)

    @classmethod
    def tearDownClass(cls):
        cls.client.close()
        cls.app.dependency_overrides.clear()
        cls.engine.dispose()
        cls.temporary_directory.cleanup()

    def setUp(self):
        with self.SessionLocal() as session:
            session.query(self.User).delete()
            session.commit()

    def valid_payload(self):
        return {
            "username": "alice",
            "display_name": "Alice",
            "password": "a secure password",
        }

    def test_registration_returns_created_user_with_safe_fields(self):
        response = self.client.post("/api/auth/register", json=self.valid_payload())

        self.assertEqual(response.status_code, 201)
        self.assertEqual(
            set(response.json()),
            {
                "id",
                "username",
                "display_name",
                "phone_number",
                "avatar_url",
                "created_at",
            },
        )
        self.assertNotIn("password", response.json())
        self.assertNotIn("password_hash", response.json())
        self.assertEqual(response.json()["username"], "alice")

    def test_registration_stores_a_password_hash(self):
        payload = self.valid_payload()
        response = self.client.post("/api/auth/register", json=payload)

        self.assertEqual(response.status_code, 201)
        with self.SessionLocal() as session:
            user = session.query(self.User).filter_by(username="alice").one()

        self.assertNotEqual(user.password_hash, payload["password"])
        self.assertTrue(verify_password(payload["password"], user.password_hash))

    def test_duplicate_username_returns_conflict(self):
        self.client.post("/api/auth/register", json=self.valid_payload())
        duplicate = self.valid_payload()
        duplicate["display_name"] = "Another Alice"

        response = self.client.post("/api/auth/register", json=duplicate)

        self.assertEqual(response.status_code, 409)

    def test_duplicate_phone_number_returns_conflict(self):
        first_user = self.valid_payload()
        first_user["phone_number"] = "+15550000001"
        self.client.post("/api/auth/register", json=first_user)

        second_user = self.valid_payload()
        second_user["username"] = "bob"
        second_user["phone_number"] = "+15550000001"
        response = self.client.post("/api/auth/register", json=second_user)

        self.assertEqual(response.status_code, 409)

    def test_phone_number_is_optional(self):
        response = self.client.post("/api/auth/register", json=self.valid_payload())

        self.assertEqual(response.status_code, 201)
        self.assertIsNone(response.json()["phone_number"])

    def test_empty_whitespace_and_overlong_fields_are_rejected(self):
        invalid_payloads = [
            {**self.valid_payload(), "username": "   "},
            {**self.valid_payload(), "display_name": "   "},
            {**self.valid_payload(), "password": "   "},
            {**self.valid_payload(), "username": "u" * 51},
            {**self.valid_payload(), "display_name": "d" * 101},
            {**self.valid_payload(), "password": "p" * 129},
            {**self.valid_payload(), "phone_number": "1" * 21},
        ]

        for payload in invalid_payloads:
            with self.subTest(payload=payload):
                response = self.client.post("/api/auth/register", json=payload)
                self.assertEqual(response.status_code, 422)

    def test_health_endpoint_still_works(self):
        response = self.client.get("/health")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ok"})


if __name__ == "__main__":
    unittest.main()
