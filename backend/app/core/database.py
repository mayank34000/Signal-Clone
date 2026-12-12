import os
from collections.abc import Generator, Mapping
from pathlib import Path

from sqlalchemy import create_engine, event
from sqlalchemy.engine import URL, make_url
from sqlalchemy.pool import NullPool
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker


DEFAULT_DATABASE_URL = "sqlite:///./data/signal_messenger.db"


def _database_configuration(environ: Mapping[str, str]) -> tuple[URL, dict]:
    """Resolve local SQLite or an explicitly configured production libSQL URL."""
    raw_url = environ.get("DATABASE_URL", DEFAULT_DATABASE_URL)
    if raw_url.startswith("postgres://"):
        raw_url = "postgresql+psycopg://" + raw_url[len("postgres://"):]
    elif raw_url.startswith("postgresql://"):
        raw_url = "postgresql+psycopg://" + raw_url[len("postgresql://"):]
    url = make_url(raw_url)
    is_vercel = bool(environ.get("VERCEL"))

    if is_vercel:
        if url.drivername != "sqlite+libsql" or url.get_backend_name() != "sqlite":
            raise RuntimeError(
                "Vercel requires DATABASE_URL=sqlite+libsql://<database-host>?secure=true; "
                "local SQLite and other databases are not accepted"
            )
        if not url.host or url.username or url.password or url.database:
            raise RuntimeError(
                "Vercel DATABASE_URL must identify a remote libSQL host without URL credentials or a file path"
            )
        if str(url.query.get("secure", "")).lower() != "true":
            raise RuntimeError("Vercel libSQL DATABASE_URL must include ?secure=true")
        if not environ.get("TURSO_AUTH_TOKEN", "").strip():
            raise RuntimeError("TURSO_AUTH_TOKEN is required for the Vercel libSQL database")
        return url, {"auth_token": environ["TURSO_AUTH_TOKEN"].strip()}

    if url.drivername == "sqlite+libsql":
        raise RuntimeError("Turso/libSQL connections are enabled only for Vercel production")

    connect_args = {"check_same_thread": False} if url.get_backend_name() == "sqlite" else {}
    return url, connect_args


DATABASE_URL = os.getenv("DATABASE_URL", DEFAULT_DATABASE_URL)
database_url, connect_args = _database_configuration(os.environ)
DATABASE_URL = str(database_url)

if (
    database_url.get_backend_name() == "sqlite"
    and database_url.database
    and database_url.database != ":memory:"
    and not database_url.database.startswith("file:")
):
    database_path = Path(database_url.database).expanduser()
    database_path.resolve().parent.mkdir(parents=True, exist_ok=True)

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
