import importlib
import sys
import tempfile
import unittest
from pathlib import Path

from sqlalchemy import create_engine, event, inspect, text
from sqlalchemy.exc import IntegrityError


class DatabaseSetupTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary_directory = tempfile.TemporaryDirectory()
        for module_name in tuple(sys.modules):
            if module_name == "app.models" or module_name.startswith("app.models."):
                sys.modules.pop(module_name, None)
        cls.database = importlib.reload(
            importlib.import_module("app.core.database")
        )
        cls.models = importlib.import_module("app.models")
        cls.database_setup = importlib.import_module("app.db_setup")

    @classmethod
    def tearDownClass(cls):
        cls.temporary_directory.cleanup()
        sys.modules.pop("app.db_setup", None)
        # test_models.py reloads the database module and needs fresh model classes.
        for module_name in tuple(sys.modules):
            if module_name == "app.models" or module_name.startswith("app.models."):
                sys.modules.pop(module_name, None)
        importlib.reload(importlib.import_module("app.core.database"))

    def make_engine(self, name: str):
        database_path = Path(self.temporary_directory.name) / name
        target_engine = create_engine(
            f"sqlite:///{database_path.as_posix()}",
            connect_args={"check_same_thread": False},
        )

        @event.listens_for(target_engine, "connect")
        def enable_foreign_keys(connection, _):
            cursor = connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

        return target_engine

    def create_legacy_database(self, name: str):
        target_engine = self.make_engine(name)
        with target_engine.begin() as connection:
            connection.exec_driver_sql(
                "CREATE TABLE users (id INTEGER PRIMARY KEY)"
            )
            connection.exec_driver_sql(
                "CREATE TABLE conversations ("
                "id INTEGER PRIMARY KEY, conversation_type TEXT NOT NULL, "
                "group_name TEXT, creator_id INTEGER NOT NULL, "
                "created_at TEXT NOT NULL, updated_at TEXT NOT NULL, "
                "FOREIGN KEY(creator_id) REFERENCES users(id))"
            )
            connection.exec_driver_sql(
                "CREATE TABLE conversation_members ("
                "id INTEGER PRIMARY KEY, conversation_id INTEGER NOT NULL, "
                "user_id INTEGER NOT NULL, left_at TEXT, "
                "FOREIGN KEY(conversation_id) REFERENCES conversations(id), "
                "FOREIGN KEY(user_id) REFERENCES users(id))"
            )
            connection.execute(
                text("INSERT INTO users(id) VALUES (:id)"),
                [{"id": 1}, {"id": 2}, {"id": 3}],
            )
        return target_engine

    def test_fresh_database_initialization_creates_current_model_schema(self):
        target_engine = self.make_engine("fresh.db")
        try:
            self.database_setup.initialize_fresh_database(target_engine)

            inspector = inspect(target_engine)
            self.assertIn("users", inspector.get_table_names())
            self.assertIn("conversation_members", inspector.get_table_names())
            columns = {
                column["name"]
                for column in inspector.get_columns("conversations")
            }
            self.assertIn("direct_user_low_id", columns)
            self.assertIn("direct_user_high_id", columns)
            self.assertTrue(
                any(
                    set(constraint["column_names"])
                    == {"direct_user_low_id", "direct_user_high_id"}
                    for constraint in inspector.get_unique_constraints("conversations")
                )
            )
        finally:
            target_engine.dispose()

    def test_fresh_initialization_refuses_to_modify_nonempty_database(self):
        target_engine = self.create_legacy_database("not-fresh.db")
        try:
            with self.assertRaisesRegex(RuntimeError, "Database is not empty"):
                self.database_setup.initialize_fresh_database(target_engine)
            self.assertEqual(
                len(inspect(target_engine).get_table_names()),
                3,
            )
        finally:
            target_engine.dispose()

    def test_upgrade_adds_columns_and_backfills_only_unambiguous_legacy_pairs(self):
        target_engine = self.create_legacy_database("legacy.db")
        try:
            with target_engine.begin() as connection:
                connection.execute(
                    text(
                        "INSERT INTO conversations "
                        "(id, conversation_type, creator_id, created_at, updated_at) "
                        "VALUES (:id, :type, 1, 'now', 'now')"
                    ),
                    [
                        {"id": 1, "type": "direct"},
                        {"id": 2, "type": "direct"},
                        {"id": 3, "type": "direct"},
                        {"id": 4, "type": "group"},
                        {"id": 5, "type": "direct"},
                    ],
                )
                connection.execute(
                    text(
                        "INSERT INTO conversation_members "
                        "(conversation_id, user_id, left_at) VALUES (:conversation_id, :user_id, NULL)"
                    ),
                    [
                        {"conversation_id": 1, "user_id": 1},
                        {"conversation_id": 1, "user_id": 2},
                        {"conversation_id": 2, "user_id": 1},
                        {"conversation_id": 2, "user_id": 3},
                        {"conversation_id": 3, "user_id": 1},
                        {"conversation_id": 3, "user_id": 2},
                        {"conversation_id": 4, "user_id": 1},
                        {"conversation_id": 4, "user_id": 2},
                        {"conversation_id": 5, "user_id": 2},
                    ],
                )

            report = self.database_setup.upgrade_database(target_engine)

            self.assertEqual(
                set(report.added_columns),
                {"direct_user_low_id", "direct_user_high_id"},
            )
            self.assertEqual(report.backfilled_conversation_ids, (2,))
            self.assertEqual(report.duplicate_legacy_pairs, ((1, 2, (1, 3)),))
            self.assertTrue(report.created_unique_index)

            with target_engine.connect() as connection:
                upgraded_columns = {
                    column["name"] for column in inspect(connection).get_columns("conversations")
                }
                self.assertIn("description", upgraded_columns)
                self.assertIn("avatar_url", upgraded_columns)
                keyed_rows = connection.execute(
                    text(
                        "SELECT id, direct_user_low_id, direct_user_high_id "
                        "FROM conversations ORDER BY id"
                    )
                ).all()
                self.assertEqual(
                    keyed_rows,
                    [
                        (1, None, None),
                        (2, 1, 3),
                        (3, None, None),
                        (4, None, None),
                        (5, None, None),
                    ],
                )
                self.assertEqual(
                    connection.scalar(text("SELECT COUNT(*) FROM conversations")),
                    5,
                )
                self.assertEqual(
                    connection.scalar(text("SELECT COUNT(*) FROM conversation_members")),
                    9,
                )

            unique_indexes = inspect(target_engine).get_indexes("conversations")
            self.assertTrue(
                any(
                    index["name"] == "uq_conversations_direct_pair"
                    and index["unique"]
                    for index in unique_indexes
                )
            )

            with self.assertRaises(IntegrityError):
                with target_engine.begin() as connection:
                    connection.execute(
                        text(
                            "INSERT INTO conversations "
                            "(id, conversation_type, creator_id, created_at, updated_at, "
                            "direct_user_low_id, direct_user_high_id) "
                            "VALUES (6, 'direct', 1, 'now', 'now', 1, 3)"
                        )
                    )
        finally:
            target_engine.dispose()

    def test_upgrade_is_safe_to_run_again_after_it_has_been_applied(self):
        target_engine = self.create_legacy_database("repeat-upgrade.db")
        try:
            self.database_setup.upgrade_database(target_engine)
            repeated_report = self.database_setup.upgrade_database(target_engine)

            self.assertEqual(repeated_report.added_columns, ())
            self.assertEqual(repeated_report.backfilled_conversation_ids, ())
            self.assertFalse(repeated_report.created_unique_index)
        finally:
            target_engine.dispose()

    def test_upgrade_completes_a_partially_added_pair_schema(self):
        target_engine = self.create_legacy_database("partial-upgrade.db")
        try:
            with target_engine.begin() as connection:
                connection.exec_driver_sql(
                    "ALTER TABLE conversations ADD COLUMN direct_user_low_id INTEGER"
                )

            report = self.database_setup.upgrade_database(target_engine)

            self.assertEqual(report.added_columns, ("direct_user_high_id",))
            columns = {
                column["name"]
                for column in inspect(target_engine).get_columns("conversations")
            }
            self.assertTrue(set(("direct_user_low_id", "direct_user_high_id")) <= columns)
        finally:
            target_engine.dispose()

    def test_upgrade_adds_message_idempotency_key_and_unique_index(self):
        target_engine = self.create_legacy_database("message-idempotency.db")
        try:
            with target_engine.begin() as connection:
                connection.exec_driver_sql(
                    "CREATE TABLE messages (id INTEGER PRIMARY KEY, "
                    "conversation_id INTEGER NOT NULL, sender_id INTEGER NOT NULL, "
                    "content TEXT, created_at TEXT NOT NULL)"
                )

            self.database_setup.upgrade_database(target_engine)

            inspector = inspect(target_engine)
            columns = {column["name"] for column in inspector.get_columns("messages")}
            self.assertIn("client_message_id", columns)
            self.assertTrue(
                any(
                    index["name"] == "uq_messages_client_idempotency"
                    and index["unique"]
                    and set(index["column_names"])
                    == {"conversation_id", "sender_id", "client_message_id"}
                    for index in inspector.get_indexes("messages")
                )
            )
        finally:
            target_engine.dispose()


if __name__ == "__main__":
    unittest.main()
