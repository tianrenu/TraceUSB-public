from pathlib import Path
import sqlite3

from sqlalchemy.pool import NullPool
from sqlalchemy.engine import Engine
from sqlmodel import Session, create_engine

from app.core.io_paths import io_path


def create_sqlite_engine(db_path: str | Path) -> Engine:
    path = Path(db_path)
    io_path(path).parent.mkdir(parents=True, exist_ok=True)

    # SQLAlchemy's URL parser cannot open a Windows extended-length SQLite
    # path (``\\?\C:\...``) reliably.  Keep the URL deliberately in-memory
    # and bind the canonical database path through the DB-API creator instead.
    # The creator is also used for ordinary paths, so there is only one path
    # handling route to exercise and package.
    def connect() -> sqlite3.Connection:
        return sqlite3.connect(str(io_path(path)), check_same_thread=False)

    return create_engine(
        "sqlite://",
        creator=connect,
        connect_args={"check_same_thread": False},
        poolclass=NullPool,
    )


def create_session(db_path: str | Path) -> Session:
    return Session(create_sqlite_engine(db_path))


def create_sqlite_read_only_engine(db_path: str | Path) -> Engine:
    path = Path(db_path)
    if not io_path(path).is_file():
        raise FileNotFoundError("Case database does not exist.")

    def connect() -> sqlite3.Connection:
        # SQLite's URI ``file:...?...mode=ro`` form is not compatible with
        # Windows extended-length paths.  ``query_only`` preserves the
        # application-level read-only contract while allowing the DB-API to
        # open both normal and >260-character paths.
        connection = sqlite3.connect(str(io_path(path)), check_same_thread=False)
        connection.execute("PRAGMA query_only = ON")
        return connection

    return create_engine(
        "sqlite://",
        creator=connect,
        connect_args={"check_same_thread": False},
        poolclass=NullPool,
    )
