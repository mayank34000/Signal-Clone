import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

import jwt
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.database import Base, get_db
from app.core.dependencies import get_current_user
from app.core.security import create_access_token
from app.models import User


JWT_SECRET = "test-only-secret-key-for-jwt-signing-32bytes"


class CurrentUserDependencyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary_directory = tempfile.TemporaryDirectory()
        cls.jwt_environment = patch.dict(
            os.environ,
            {"JWT_SECRET_KEY": JWT_SECRET},
        )
        cls.jwt_environment.start()

        cls.get_db = get_db
        cls.User = User

        database_path = Path(cls.temporary_directory.name) / "dependencies.db"
        cls.engine = create_engine(
            f"sqlite:///{database_path.as_posix()}",
            connect_args={"check_same_thread": False},
        )
        Base.metadata.create_all(bind=cls.engine)
        cls.SessionLocal = sessionmaker(
            autoflush=False,
            autocommit=False,
            bind=cls.engine,
        )

        cls.app = FastAPI()

        def protected_user(user=Depends(get_current_user)):
            return {"id": user.id, "username": user.username}

        cls.app.get("/protected")(protected_user)

        def override_get_db():
            session = cls.SessionLocal()
            try:
                yield session
            finally:
                session.close()

        cls.app.dependency_overrides[cls.get_db] = override_get_db
        cls.client = TestClient(cls.app)

    @classmethod
    def tearDownClass(cls):
        cls.client.close()
        cls.app.dependency_overrides.clear()
        cls.engine.dispose()
        cls.temporary_directory.cleanup()
        cls.jwt_environment.stop()
        # test_models.py reloads the database module and needs models bound to its new Base.
        for module_name in tuple(sys.modules):
            if module_name == "app.models" or module_name.startswith("app.models."):
                sys.modules.pop(module_name, None)

    def setUp(self):
        with self.SessionLocal() as session:
            session.query(self.User).delete()
            user = self.User(
                username="alice",
                display_name="Alice",
                password_hash="test-hash",
            )
            session.add(user)
            session.commit()
            session.refresh(user)
            self.user_id = user.id

    def make_token(self, claims):
        return jwt.encode(claims, JWT_SECRET, algorithm="HS256")

    def assert_unauthorized(self, response):
        self.assertEqual(response.status_code, 401)
        self.assertEqual(
            response.headers.get("www-authenticate"),
            "Bearer",
        )
        self.assertEqual(response.json()["detail"], "Could not validate credentials")

    def test_valid_token_returns_the_matching_database_user(self):
        token = create_access_token(str(self.user_id))

        response = self.client.get(
            "/protected",
            headers={"Authorization": f"Bearer {token}"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json(),
            {"id": self.user_id, "username": "alice"},
        )

    def test_missing_credentials_return_unauthorized(self):
        self.assert_unauthorized(self.client.get("/protected"))

    def test_malformed_authorization_header_returns_unauthorized(self):
        for authorization in ("Basic credentials", "Bearer"):
            with self.subTest(authorization=authorization):
                response = self.client.get(
                    "/protected",
                    headers={"Authorization": authorization},
                )
                self.assert_unauthorized(response)

    def test_invalid_token_returns_unauthorized(self):
        response = self.client.get(
            "/protected",
            headers={"Authorization": "Bearer not-a-valid-token"},
        )
        self.assert_unauthorized(response)

    def test_expired_token_returns_unauthorized(self):
        token = self.make_token(
            {
                "sub": str(self.user_id),
                "exp": datetime.now(timezone.utc) - timedelta(seconds=1),
            }
        )

        response = self.client.get(
            "/protected",
            headers={"Authorization": f"Bearer {token}"},
        )
        self.assert_unauthorized(response)

    def test_missing_subject_returns_unauthorized(self):
        token = self.make_token(
            {"exp": datetime.now(timezone.utc) + timedelta(minutes=5)}
        )

        response = self.client.get(
            "/protected",
            headers={"Authorization": f"Bearer {token}"},
        )
        self.assert_unauthorized(response)

    def test_non_integer_or_non_positive_subject_returns_unauthorized(self):
        for subject in ("not-an-integer", "0", "-1", "9" * 5000):
            with self.subTest(subject=subject):
                token = self.make_token(
                    {
                        "sub": subject,
                        "exp": datetime.now(timezone.utc) + timedelta(minutes=5),
                    }
                )
                response = self.client.get(
                    "/protected",
                    headers={"Authorization": f"Bearer {token}"},
                )
                self.assert_unauthorized(response)

    def test_token_for_nonexistent_user_returns_unauthorized(self):
        token = create_access_token("999999")

        response = self.client.get(
            "/protected",
            headers={"Authorization": f"Bearer {token}"},
        )
        self.assert_unauthorized(response)


if __name__ == "__main__":
    unittest.main()
