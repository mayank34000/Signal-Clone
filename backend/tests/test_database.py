import importlib
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from sqlalchemy import text


class DatabaseConfigurationTests(unittest.TestCase):
    def test_vercel_rejects_ephemeral_sqlite_and_missing_turso_credentials(self):
        database = importlib.import_module("app.core.database")
        with self.assertRaisesRegex(RuntimeError, r"sqlite\+libsql"):
            database._database_configuration({"VERCEL": "1"})
        with self.assertRaisesRegex(RuntimeError, "TURSO_AUTH_TOKEN"):
            database._database_configuration({
                "VERCEL": "1",
                "DATABASE_URL": "sqlite+libsql://signal-db.turso.io?secure=true",
            })

    def test_vercel_accepts_only_secure_remote_libsql_with_token(self):
        database = importlib.import_module("app.core.database")
        url, connect_args = database._database_configuration({
            "VERCEL": "1",
            "DATABASE_URL": "sqlite+libsql://signal-db.turso.io?secure=true",
            "TURSO_AUTH_TOKEN": "private-test-token",
        })
        self.assertEqual(url.drivername, "sqlite+libsql")
        self.assertEqual(url.host, "signal-db.turso.io")
        self.assertEqual(connect_args, {"auth_token": "private-test-token"})

        for invalid_url in (
            "sqlite:///./ephemeral.db",
            "postgresql://db.example.test/app",
            "sqlite+libsql://signal-db.turso.io",
            "sqlite+libsql:///./local.db?secure=true",
        ):
            with self.subTest(url=invalid_url), self.assertRaises(RuntimeError):
                database._database_configuration({
                    "VERCEL": "1",
                    "DATABASE_URL": invalid_url,
                    "TURSO_AUTH_TOKEN": "private-test-token",
                })

    def test_local_default_remains_file_sqlite(self):
        database = importlib.import_module("app.core.database")
        url, connect_args = database._database_configuration({})
        self.assertEqual(url.drivername, "sqlite")
        self.assertTrue(url.database.endswith("data/signal_messenger.db"))
        self.assertEqual(connect_args, {"check_same_thread": False})

    def test_engine_session_and_dependency_use_temporary_database(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            database_path = Path(temporary_directory) / "nested" / "test.db"
            database_url = f"sqlite:///{database_path.as_posix()}"

            with patch.dict(os.environ, {"DATABASE_URL": database_url}):
                database = importlib.import_module("app.core.database")
                database = importlib.reload(database)

            try:
                self.assertTrue(database_path.parent.is_dir())

                with database.engine.connect() as connection:
                    self.assertEqual(
                        connection.execute(text("SELECT 1")).scalar_one(),
                        1,
                    )

                session = database.SessionLocal()
                connection = session.connection()
                self.assertEqual(session.execute(text("SELECT 1")).scalar_one(), 1)
                session.close()
                self.assertTrue(connection.closed)

                mock_session = Mock()
                with patch.object(database, "SessionLocal", return_value=mock_session):
                    dependency = database.get_db()
                    self.assertIs(next(dependency), mock_session)
                    with self.assertRaises(StopIteration):
                        next(dependency)
                mock_session.close.assert_called_once_with()
            finally:
                database.engine.dispose()


if __name__ == "__main__":
    unittest.main()
