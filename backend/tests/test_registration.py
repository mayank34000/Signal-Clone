import importlib
import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

import jwt
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.security import (
    create_access_token,
    decode_access_token,
    verify_password,
)


class UserRegistrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary_directory = tempfile.TemporaryDirectory()
        cls.jwt_environment = patch.dict(
            os.environ,
            {
                "JWT_SECRET_KEY": "test-only-secret-key-for-jwt-signing-32bytes",
                "JWT_ACCESS_TOKEN_EXPIRE_MINUTES": "30",
            },
        )
        cls.jwt_environment.start()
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
        cls.jwt_environment.stop()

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

    def register_valid_user(self):
        response = self.client.post("/api/auth/register", json=self.valid_payload())
        self.assertEqual(response.status_code, 201)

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

    def test_login_returns_signed_token_with_user_claims(self):
        self.register_valid_user()
        response = self.client.post(
            "/api/auth/login",
            json={"username": "alice", "password": "a secure password"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(set(response.json()), {"access_token", "token_type"})
        self.assertEqual(response.json()["token_type"], "bearer")

        token = response.json()["access_token"]
        claims = jwt.decode(
            token,
            "test-only-secret-key-for-jwt-signing-32bytes",
            algorithms=["HS256"],
        )
        with self.SessionLocal() as session:
            user = session.query(self.User).filter_by(username="alice").one()

        self.assertEqual(claims["sub"], str(user.id))
        self.assertGreater(claims["exp"], datetime.now(timezone.utc).timestamp())

    def test_login_with_invalid_password_returns_generic_unauthorized(self):
        self.register_valid_user()
        response = self.client.post(
            "/api/auth/login",
            json={"username": "alice", "password": "wrong password"},
        )

        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.json()["detail"], "Invalid username or password")

    def test_login_with_unknown_username_returns_same_error(self):
        response = self.client.post(
            "/api/auth/login",
            json={"username": "unknown", "password": "any password"},
        )

        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.json()["detail"], "Invalid username or password")

    def test_direct_registration_then_login_and_missing_secret_response(self):
        from fastapi import HTTPException

        from app.api.auth import login_user, register_user
        from app.schemas.auth import LoginRequest, UserRegistrationRequest

        payload = UserRegistrationRequest(
            username="flow-check",
            display_name="Flow Check",
            password="a secure password",
        )
        with self.SessionLocal() as session, patch.dict(
            os.environ,
            {"JWT_SECRET_KEY": "test-only-secret-key-for-jwt-signing-32bytes"},
        ):
            created = register_user(payload, session)
            stored = session.query(self.User).filter_by(username="flow-check").one()
            self.assertEqual(created.id, stored.id)
            self.assertTrue(verify_password("a secure password", stored.password_hash))

            response = login_user(
                LoginRequest(username="flow-check", password="a secure password"),
                session,
            )
            claims = decode_access_token(response.access_token)
            self.assertEqual(response.token_type, "bearer")
            self.assertEqual(claims["sub"], str(stored.id))

            with self.assertRaises(HTTPException) as invalid:
                login_user(LoginRequest(username="flow-check", password="wrong password"), session)
            self.assertEqual(invalid.exception.status_code, 401)

        with self.SessionLocal() as session, patch.dict(os.environ):
            os.environ.pop("JWT_SECRET_KEY", None)
            with self.assertRaises(HTTPException) as missing_secret:
                login_user(
                    LoginRequest(username="flow-check", password="a secure password"),
                    session,
                )
            self.assertEqual(missing_secret.exception.status_code, 503)

            with self.assertRaises(HTTPException) as registration_blocked:
                register_user(
                    UserRegistrationRequest(
                        username="blocked-flow",
                        display_name="Blocked Flow",
                        password="a secure password",
                    ),
                    session,
                )
            self.assertEqual(registration_blocked.exception.status_code, 503)
            self.assertIsNone(session.query(self.User).filter_by(username="blocked-flow").first())

    def test_expired_access_token_is_rejected(self):
        expired_token = jwt.encode(
            {
                "sub": "123",
                "exp": datetime.now(timezone.utc) - timedelta(seconds=1),
            },
            os.environ["JWT_SECRET_KEY"],
            algorithm="HS256",
        )

        with self.assertRaises(jwt.ExpiredSignatureError):
            decode_access_token(expired_token)

    def test_access_token_rejects_different_signing_secret(self):
        token = create_access_token(subject="123")
        different_secret = "another-test-secret-key-with-at-least-32-bytes"

        with patch.dict(os.environ, {"JWT_SECRET_KEY": different_secret}):
            with self.assertRaises(jwt.InvalidSignatureError):
                decode_access_token(token)

    def test_missing_jwt_secret_is_rejected(self):
        with patch.dict(os.environ):
            os.environ.pop("JWT_SECRET_KEY", None)
            with self.assertRaisesRegex(RuntimeError, "JWT_SECRET_KEY"):
                create_access_token(subject="123")

    def test_short_jwt_secret_is_rejected(self):
        with patch.dict(os.environ, {"JWT_SECRET_KEY": "s" * 31}):
            with self.assertRaisesRegex(RuntimeError, "32 bytes"):
                create_access_token(subject="123")

    def test_zero_custom_token_expiration_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "greater than zero"):
            create_access_token(subject="123", expires_delta=timedelta(0))

    def test_negative_custom_token_expiration_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "greater than zero"):
            create_access_token(subject="123", expires_delta=timedelta(seconds=-1))


if __name__ == "__main__":
    unittest.main()
