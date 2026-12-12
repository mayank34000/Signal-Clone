import os
from collections.abc import Generator
from pathlib import Path

from sqlalchemy import create_engine, event
from sqlalchemy.engine import make_url
from sqlalchemy.pool import NullPool
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker


DATABASE_URL = os.getenv(
    "DATABASE_URL",
    "sqlite:///./data/signal_messenger.db",
)
if DATABASE_URL.startswith("postgres://"):
    DATABASE_URL = "postgresql+psycopg://" + DATABASE_URL[len("postgres://"):]
elif DATABASE_URL.startswith("postgresql://"):
    DATABASE_URL = "postgresql+psycopg://" + DATABASE_URL[len("postgresql://"):]
database_url = make_url(DATABASE_URL)

if os.getenv("VERCEL") and database_url.get_backend_name() == "sqlite":
    raise RuntimeError("Vercel deployment requires a persistent DATABASE_URL; SQLite storage is ephemeral")

if (
    database_url.get_backend_name() == "sqlite"
    and database_url.database
    and database_url.database != ":memory:"
    and not database_url.database.startswith("file:")
):
    database_path = Path(database_url.database).expanduser()
    database_path.resolve().parent.mkdir(parents=True, exist_ok=True)

connect_args = (
    {"check_same_thread": False}
    if database_url.get_backend_name() == "sqlite"
    else {}
)

engine_options = {"pool_pre_ping": True}
if os.getenv("VERCEL"):
    engine_options["poolclass"] = NullPool
engine = create_engine(database_url, connect_args=connect_args, **engine_options)

if database_url.get_backend_name() == "sqlite":
    @event.listens_for(engine, "connect")
    def enable_sqlite_foreign_keys(connection, _):
        cursor = connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

SessionLocal = sessionmaker(autoflush=False, autocommit=False, bind=engine)


class Base(DeclarativeBase):
    pass


def get_db() -> Generator[Session, None, None]:
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()
