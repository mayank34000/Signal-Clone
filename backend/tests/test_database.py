import importlib
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from sqlalchemy import text


class DatabaseConfigurationTests(unittest.TestCase):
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
