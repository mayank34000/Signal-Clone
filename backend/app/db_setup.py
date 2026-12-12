"""Explicit SQLite database initialization and upgrade commands.

Run from the backend directory with ``python -m app.db_setup init`` for a
new, empty database or ``python -m app.db_setup upgrade`` for an existing one.
These operations are never run automatically by FastAPI startup.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass

from sqlalchemy import Engine, inspect, text

from app.core.database import Base, engine
from app import models as _models  # Import models so their tables register on Base.


PAIR_COLUMNS = ("direct_user_low_id", "direct_user_high_id")
PAIR_INDEX_NAME = "uq_conversations_direct_pair"
MESSAGE_IDEMPOTENCY_INDEX = "uq_messages_client_idempotency"


@dataclass(frozen=True)
class UpgradeReport:
    added_columns: tuple[str, ...]
    backfilled_conversation_ids: tuple[int, ...]
    duplicate_legacy_pairs: tuple[tuple[int, int, tuple[int, ...]], ...]
    created_unique_index: bool


def _require_sqlite(target_engine: Engine) -> None:
    if target_engine.dialect.name != "sqlite":
        raise RuntimeError("This database setup utility currently supports SQLite only")


def initialize_fresh_database(target_engine: Engine = engine) -> None:
    """Create the current model schema only when the database has no tables."""
    if target_engine.dialect.name != "sqlite":
        with target_engine.connect() as connection:
            if inspect(connection).get_table_names():
                raise RuntimeError("Database is not empty. Use the upgrade command for an existing database.")
            Base.metadata.create_all(bind=connection)
        return

    with target_engine.connect() as connection:
        connection.exec_driver_sql("BEGIN IMMEDIATE")
        try:
            existing_tables = inspect(connection).get_table_names()
            if existing_tables:
                raise RuntimeError(
                    "Database is not empty. Use the upgrade command for an existing database."
                )

            Base.metadata.create_all(bind=connection)
            connection.commit()
        except Exception:
            connection.rollback()
            raise


def _has_unique_pair_constraint(connection) -> bool:
    inspector = inspect(connection)
    pair_columns = set(PAIR_COLUMNS)

    constraints = inspector.get_unique_constraints("conversations")
    indexes = inspector.get_indexes("conversations")
    return any(
        set(item.get("column_names") or []) == pair_columns
        for item in [*constraints, *indexes]
        if item.get("unique", True)
    )


def _inspect_legacy_direct_pairs(connection):
    rows = connection.execute(
        text(
            "SELECT c.id, c.direct_user_low_id, c.direct_user_high_id, cm.user_id "
            "FROM conversations AS c "
            "LEFT JOIN conversation_members AS cm "
            "ON cm.conversation_id = c.id AND cm.left_at IS NULL "
            "WHERE c.conversation_type = 'direct' "
            "ORDER BY c.id, cm.user_id"
        )
    ).mappings()

    conversations = {}
    for row in rows:
        conversation = conversations.setdefault(
            row["id"],
            {
                "low": row["direct_user_low_id"],
                "high": row["direct_user_high_id"],
                "members": set(),
            },
        )
        if row["user_id"] is not None:
            conversation["members"].add(row["user_id"])

    keyed_pairs = {}
    candidate_pairs = {}
    for conversation_id, conversation in conversations.items():
        low = conversation["low"]
        high = conversation["high"]
        members = conversation["members"]

        if (low is None) != (high is None):
            raise RuntimeError(
                f"Conversation {conversation_id} has an incomplete direct pair key"
            )

        if low is not None:
            if low >= high:
                raise RuntimeError(
                    f"Conversation {conversation_id} has a non-canonical pair key"
                )
            keyed_pairs.setdefault((low, high), []).append(conversation_id)
            if len(members) == 2 and members != {low, high}:
                raise RuntimeError(
                    f"Conversation {conversation_id} pair key does not match its active members"
                )
            continue

        if len(members) == 2:
            pair = tuple(sorted(members))
            candidate_pairs.setdefault(pair, []).append(conversation_id)

    duplicate_keyed_pairs = {
        pair: ids for pair, ids in keyed_pairs.items() if len(ids) > 1
    }
    if duplicate_keyed_pairs:
        details = "; ".join(
            f"{pair}: conversations {ids}"
            for pair, ids in sorted(duplicate_keyed_pairs.items())
        )
        raise RuntimeError(f"Duplicate direct pair keys already exist: {details}")

    return keyed_pairs, candidate_pairs


def upgrade_database(target_engine: Engine = engine) -> UpgradeReport:
    """Add direct-pair keys and backfill only unambiguous legacy conversations.

    Duplicate legacy pairs are preserved with NULL keys and returned in the
    report; this utility never merges or deletes conversations or memberships.
    Re-running the upgrade checks the current schema and is safe.
    """
    if target_engine.dialect.name == "postgresql":
        from app.models.message_receipt import MessageReceipt

        with target_engine.begin() as connection:
            connection.exec_driver_sql(
                "ALTER TABLE conversations ADD COLUMN IF NOT EXISTS description VARCHAR(500)"
            )
            connection.exec_driver_sql(
                "ALTER TABLE conversations ADD COLUMN IF NOT EXISTS avatar_url VARCHAR(2048)"
            )
            MessageReceipt.__table__.create(connection, checkfirst=True)
            connection.exec_driver_sql(
                "CREATE INDEX IF NOT EXISTS ix_conversation_members_conversation_left_at "
                "ON conversation_members (conversation_id, left_at)"
            )
            connection.exec_driver_sql(
                "INSERT INTO message_receipts (message_id, recipient_id, status, sent_at) "
                "SELECT m.id, cm.user_id, 'sent', CURRENT_TIMESTAMP "
                "FROM messages AS m JOIN conversation_members AS cm "
                "ON cm.conversation_id = m.conversation_id "
                "WHERE cm.user_id != m.sender_id AND cm.left_at IS NULL "
                "ON CONFLICT (message_id, recipient_id) DO NOTHING"
            )
        return UpgradeReport((), (), (), False)
    _require_sqlite(target_engine)
    added_columns: list[str] = []
    backfilled_ids: list[int] = []
    duplicate_legacy_pairs: list[tuple[int, int, tuple[int, ...]]] = []
    created_unique_index = False

    with target_engine.connect() as connection:
        connection.exec_driver_sql("BEGIN IMMEDIATE")
        try:
            inspector = inspect(connection)
            tables = set(inspector.get_table_names())
            required_tables = {"users", "conversations", "conversation_members"}
            missing_tables = required_tables - tables
            if missing_tables:
                raise RuntimeError(
                    "Existing database is missing required tables: "
                    + ", ".join(sorted(missing_tables))
                )

            if "messages" in tables:
                # Receipts were introduced before this migration was wired into
                # the existing-database upgrade path. Create only the missing
                # normalized table; never rebuild or rewrite existing messages.
                if "message_receipts" not in tables:
                    from app.models.message_receipt import MessageReceipt

                    MessageReceipt.__table__.create(connection, checkfirst=True)
                    tables.add("message_receipts")
                if "message_receipts" in tables:
                    connection.exec_driver_sql(
                        "INSERT OR IGNORE INTO message_receipts "
                        "(message_id, recipient_id, status, sent_at) "
                        "SELECT m.id, cm.user_id, 'sent', CURRENT_TIMESTAMP "
                        "FROM messages AS m JOIN conversation_members AS cm "
                        "ON cm.conversation_id = m.conversation_id "
                        "WHERE cm.user_id != m.sender_id AND cm.left_at IS NULL"
                    )
                message_columns = {
                    column["name"]
                    for column in inspect(connection).get_columns("messages")
                }
                if "client_message_id" not in message_columns:
                    connection.exec_driver_sql(
                        "ALTER TABLE messages ADD COLUMN client_message_id VARCHAR(100)"
                    )
                message_indexes = {
                    index["name"]: index
                    for index in inspect(connection).get_indexes("messages")
                }
                has_message_idempotency_key = any(
                    set(item.get("column_names") or [])
                    == {"conversation_id", "sender_id", "client_message_id"}
                    for item in [
                        *inspect(connection).get_unique_constraints("messages"),
                        *message_indexes.values(),
                    ]
                    if item.get("unique", True)
                )
                if not has_message_idempotency_key:
                    connection.exec_driver_sql(
                        f"CREATE UNIQUE INDEX {MESSAGE_IDEMPOTENCY_INDEX} "
                        "ON messages (conversation_id, sender_id, client_message_id)"
                    )

            member_indexes = {index["name"] for index in inspect(connection).get_indexes("conversation_members")}
            if "ix_conversation_members_conversation_left_at" not in member_indexes:
                connection.exec_driver_sql(
                    "CREATE INDEX ix_conversation_members_conversation_left_at "
                    "ON conversation_members (conversation_id, left_at)"
                )

            columns = {
                column["name"]
                for column in inspect(connection).get_columns("conversations")
            }
            if "description" not in columns:
                connection.exec_driver_sql(
                    "ALTER TABLE conversations ADD COLUMN description VARCHAR(500)"
                )
            if "avatar_url" not in columns:
                connection.exec_driver_sql(
                    "ALTER TABLE conversations ADD COLUMN avatar_url VARCHAR(2048)"
                )
            for column_name in PAIR_COLUMNS:
                if column_name not in columns:
                    connection.exec_driver_sql(
                        f"ALTER TABLE conversations ADD COLUMN {column_name} "
                        f"INTEGER REFERENCES users(id)"
                    )
                    added_columns.append(column_name)

            keyed_pairs, candidate_pairs = _inspect_legacy_direct_pairs(connection)
            for pair, conversation_ids in sorted(candidate_pairs.items()):
                if len(conversation_ids) > 1 or pair in keyed_pairs:
                    duplicate_ids = tuple(
                        sorted([*keyed_pairs.get(pair, []), *conversation_ids])
                    )
                    duplicate_legacy_pairs.append(
                        (pair[0], pair[1], duplicate_ids)
                    )
                    continue

                conversation_id = conversation_ids[0]
                connection.execute(
                    text(
                        "UPDATE conversations "
                        "SET direct_user_low_id = :low, direct_user_high_id = :high "
                        "WHERE id = :conversation_id "
                        "AND direct_user_low_id IS NULL "
                        "AND direct_user_high_id IS NULL"
                    ),
                    {
                        "low": pair[0],
                        "high": pair[1],
                        "conversation_id": conversation_id,
                    },
                )
                backfilled_ids.append(conversation_id)

            if not _has_unique_pair_constraint(connection):
                named_indexes = {
                    index["name"]: index
                    for index in inspect(connection).get_indexes("conversations")
                }
                if PAIR_INDEX_NAME in named_indexes:
                    raise RuntimeError(
                        f"Index {PAIR_INDEX_NAME} exists with an unexpected definition"
                    )
                # SQLite cannot add a table UNIQUE constraint in place, so existing
                # databases receive the equivalent unique index here.
                connection.exec_driver_sql(
                    f"CREATE UNIQUE INDEX {PAIR_INDEX_NAME} "
                    "ON conversations (direct_user_low_id, direct_user_high_id)"
                )
                created_unique_index = True

            connection.commit()
        except Exception:
            connection.rollback()
            raise

    return UpgradeReport(
        added_columns=tuple(added_columns),
        backfilled_conversation_ids=tuple(backfilled_ids),
        duplicate_legacy_pairs=tuple(duplicate_legacy_pairs),
        created_unique_index=created_unique_index,
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Initialize or upgrade the Signal SQLite database")
    parser.add_argument("command", choices=("init", "upgrade"))
    command = parser.parse_args().command

    if command == "init":
        initialize_fresh_database()
        print("Created the current database schema.")
        return

    report = upgrade_database()
    print(f"Added columns: {', '.join(report.added_columns) or 'none'}")
    print(f"Backfilled conversations: {len(report.backfilled_conversation_ids)}")
    print(f"Created unique pair index: {report.created_unique_index}")
    if report.duplicate_legacy_pairs:
        print("Unchanged duplicate legacy pairs (review manually):")
        for low_id, high_id, conversation_ids in report.duplicate_legacy_pairs:
            print(f"  users {low_id}/{high_id}: conversations {conversation_ids}")


if __name__ == "__main__":
    main()
