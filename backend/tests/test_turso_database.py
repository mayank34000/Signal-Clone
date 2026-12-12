"""Integration coverage for the SQLite-compatible libSQL SQLAlchemy dialect.

The local dialect tests run only where sqlalchemy-libsql supports its driver
(Linux/macOS). A remote Turso smoke test is opt-in through a dedicated test URL;
it never reuses DATABASE_URL.
"""

from __future__ import annotations

import importlib.util
import os
import platform
import tempfile
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch

from sqlalchemy import create_engine, event, inspect, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import models
from app.core.database import Base
from app.db_setup import initialize_fresh_database, upgrade_database


_LIBSQL_SUPPORTED = (
    platform.system() in {"Linux", "Darwin"}
    and importlib.util.find_spec("sqlalchemy_libsql") is not None
)


@unittest.skipUnless(
    _LIBSQL_SUPPORTED,
    "sqlalchemy-libsql is installed for Linux/macOS production deployments",
)
class LibsqlDialectTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "libsql-test.db"
        self.engine = create_engine(f"sqlite+libsql:///{self.path.as_posix()}")

        @event.listens_for(self.engine, "connect")
        def enable_foreign_keys(connection, _record):
            connection.execute("PRAGMA foreign_keys=ON")

    def tearDown(self):
        self.engine.dispose()
        self.temp.cleanup()

    def test_connection_schema_initialization_and_orm_crud(self):
        with self.engine.connect() as connection:
            self.assertEqual(connection.scalar(text("SELECT 1")), 1)
            self.assertEqual(connection.scalar(text("PRAGMA foreign_keys")), 1)

        initialize_fresh_database(self.engine)
        self.assertTrue({"users", "messages", "reactions"}.issubset(
            set(inspect(self.engine).get_table_names())
        ))

        with Session(self.engine) as session:
            user = models.User(
                username="libsql-user",
                display_name="LibSQL User",
                password_hash="test-only-hash",
            )
            session.add(user)
            session.commit()
            user_id = user.id

        with Session(self.engine) as session:
            saved = session.scalar(select(models.User).where(models.User.id == user_id))
            self.assertEqual(saved.username, "libsql-user")
            self.assertEqual(saved.display_name, "LibSQL User")
            session.add(models.Contact(owner_id=user_id, contact_user_id=user_id + 1000))
            with self.assertRaises(IntegrityError):
                session.commit()
            session.rollback()

    def test_upgrade_migrates_legacy_sqlite_schema_idempotently(self):
        with self.engine.begin() as connection:
            connection.exec_driver_sql(
                "CREATE TABLE users (id INTEGER PRIMARY KEY, username TEXT, "
                "display_name TEXT, password_hash TEXT, created_at TEXT)"
            )
            connection.exec_driver_sql(
                "CREATE TABLE conversations (id INTEGER PRIMARY KEY, "
                "conversation_type TEXT NOT NULL, group_name TEXT, creator_id INTEGER NOT NULL, "
                "created_at TEXT NOT NULL, updated_at TEXT NOT NULL)"
            )
            connection.exec_driver_sql(
                "CREATE TABLE conversation_members (id INTEGER PRIMARY KEY, "
                "conversation_id INTEGER NOT NULL, user_id INTEGER NOT NULL, left_at TEXT)"
            )
            connection.execute(text(
                "INSERT INTO users (id, username, display_name, password_hash, created_at) "
                "VALUES (1, 'alice', 'Alice', 'hash', CURRENT_TIMESTAMP), "
                "(2, 'bob', 'Bob', 'hash', CURRENT_TIMESTAMP)"
            ))
            connection.execute(text(
                "INSERT INTO conversations (id, conversation_type, creator_id, created_at, updated_at) "
                "VALUES (1, 'direct', 1, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
            ))
            connection.execute(text(
                "INSERT INTO conversation_members (conversation_id, user_id) VALUES (1, 1), (1, 2)"
            ))

        first = upgrade_database(self.engine)
        second = upgrade_database(self.engine)
        columns = {column["name"] for column in inspect(self.engine).get_columns("conversations")}
        self.assertIn("direct_user_low_id", columns)
        self.assertIn("direct_user_high_id", columns)
        with self.engine.connect() as connection:
            self.assertEqual(connection.scalar(text(
                "SELECT direct_user_low_id FROM conversations WHERE id=1"
            )), 1)
            self.assertEqual(connection.scalar(text(
                "SELECT direct_user_high_id FROM conversations WHERE id=1"
            )), 2)
        self.assertTrue(first.created_unique_index)
        self.assertFalse(second.created_unique_index)


@unittest.skipUnless(
    os.getenv("TURSO_TEST_DATABASE_URL") and os.getenv("TURSO_TEST_AUTH_TOKEN"),
    "set dedicated empty TURSO_TEST_DATABASE_URL and TURSO_TEST_AUTH_TOKEN to run remote integration tests",
)
class RemoteTursoIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not _LIBSQL_SUPPORTED:
            raise unittest.SkipTest("sqlalchemy-libsql is available only on Linux/macOS")
        cls.engine = create_engine(
            os.environ["TURSO_TEST_DATABASE_URL"],
            connect_args={"auth_token": os.environ["TURSO_TEST_AUTH_TOKEN"]},
            pool_pre_ping=True,
        )

        @event.listens_for(cls.engine, "connect")
        def enable_foreign_keys(connection, _record):
            connection.execute("PRAGMA foreign_keys=ON")

    @classmethod
    def tearDownClass(cls):
        if hasattr(cls, "engine"):
            cls.engine.dispose()

    def assert_remote_database_is_empty(self):
        if inspect(self.engine).get_table_names():
            self.skipTest("remote integration tests require a dedicated empty Turso test database")

    def test_remote_connection_and_crud(self):
        self.assert_remote_database_is_empty()
        table_name = f"codex_turso_smoke_{uuid.uuid4().hex}"
        try:
            with self.engine.begin() as connection:
                connection.exec_driver_sql(
                    f"CREATE TABLE {table_name} (id INTEGER PRIMARY KEY, value TEXT NOT NULL)"
                )
                result = connection.execute(
                    text(f"INSERT INTO {table_name} (value) VALUES (:value)"),
                    {"value": "persisted"},
                )
                row = connection.execute(
                    text(f"SELECT value FROM {table_name} WHERE id=:id"),
                    {"id": result.lastrowid},
                ).scalar_one()
                self.assertEqual(row, "persisted")
                connection.execute(
                    text(f"DELETE FROM {table_name} WHERE id=:id"),
                    {"id": result.lastrowid},
                )
                connection.exec_driver_sql(f"DROP TABLE {table_name}")
        finally:
            with self.engine.begin() as connection:
                connection.exec_driver_sql(f"DROP TABLE IF EXISTS {table_name}")

    def test_remote_schema_initialization_and_orm_crud(self):
        self.assert_remote_database_is_empty()
        try:
            initialize_fresh_database(self.engine)
            with Session(self.engine) as session:
                session.add(models.User(
                    username="remote-libsql-user",
                    display_name="Remote LibSQL User",
                    password_hash="test-only-hash",
                ))
                session.commit()
                saved = session.scalar(select(models.User).where(
                    models.User.username == "remote-libsql-user"
                ))
                self.assertIsNotNone(saved)
        finally:
            Base.metadata.drop_all(self.engine, checkfirst=True)

    def test_remote_legacy_migration_is_compatible_and_idempotent(self):
        self.assert_remote_database_is_empty()
        try:
            with self.engine.begin() as connection:
                connection.exec_driver_sql(
                    "CREATE TABLE users (id INTEGER PRIMARY KEY, username TEXT, "
                    "display_name TEXT, password_hash TEXT, created_at TEXT)"
                )
                connection.exec_driver_sql(
                    "CREATE TABLE conversations (id INTEGER PRIMARY KEY, "
                    "conversation_type TEXT NOT NULL, group_name TEXT, creator_id INTEGER NOT NULL, "
                    "created_at TEXT NOT NULL, updated_at TEXT NOT NULL)"
                )
                connection.exec_driver_sql(
                    "CREATE TABLE conversation_members (id INTEGER PRIMARY KEY, "
                    "conversation_id INTEGER NOT NULL, user_id INTEGER NOT NULL, left_at TEXT)"
                )
                connection.execute(text(
                    "INSERT INTO users (id, username, display_name, password_hash, created_at) "
                    "VALUES (1, 'alice', 'Alice', 'hash', CURRENT_TIMESTAMP), "
                    "(2, 'bob', 'Bob', 'hash', CURRENT_TIMESTAMP)"
                ))
                connection.execute(text(
                    "INSERT INTO conversations (id, conversation_type, creator_id, created_at, updated_at) "
                    "VALUES (1, 'direct', 1, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
                ))
                connection.execute(text(
                    "INSERT INTO conversation_members (conversation_id, user_id) VALUES (1, 1), (1, 2)"
                ))

            first = upgrade_database(self.engine)
            second = upgrade_database(self.engine)
            with self.engine.connect() as connection:
                self.assertEqual(connection.scalar(text(
                    "SELECT direct_user_low_id FROM conversations WHERE id=1"
                )), 1)
                self.assertEqual(connection.scalar(text(
                    "SELECT direct_user_high_id FROM conversations WHERE id=1"
                )), 2)
            self.assertTrue(first.created_unique_index)
            self.assertFalse(second.created_unique_index)
        finally:
            Base.metadata.drop_all(self.engine, checkfirst=True)


if __name__ == "__main__":
    unittest.main()
