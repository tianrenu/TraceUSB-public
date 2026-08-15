from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest
from sqlalchemy import text
from sqlalchemy.exc import OperationalError
from sqlmodel import Session

from app.core.io_paths import io_path
from app.db.session import create_sqlite_engine, create_sqlite_read_only_engine


def _long_db_path(tmp_path: Path) -> Path:
    # Keep the case directory itself below the Windows directory rename edge,
    # while making the database path cross MAX_PATH.  The fixture is valid on
    # POSIX too, where the same path remains an ordinary long filename.
    name_len = max(20, 230 - len(str(tmp_path)) - 32)
    return tmp_path / ("h" * name_len) / ("case-" + "L" * 60) / "case.db"


def test_sqlite_engine_opens_windows_extended_length_database(tmp_path: Path):
    db_path = _long_db_path(tmp_path)
    assert len(str(db_path)) > 260

    engine = create_sqlite_engine(db_path)
    with Session(engine) as session:
        session.exec(text("CREATE TABLE sample (value INTEGER NOT NULL)"))
        session.exec(text("INSERT INTO sample (value) VALUES (7)"))
        session.commit()

    assert io_path(db_path).is_file()
    with sqlite3.connect(str(io_path(db_path))) as connection:
        assert connection.execute("SELECT value FROM sample").fetchone() == (7,)


def test_sqlite_read_only_engine_preserves_query_only_for_long_database(
    tmp_path: Path,
):
    db_path = _long_db_path(tmp_path)
    assert len(str(db_path)) > 260
    writable = create_sqlite_engine(db_path)
    with writable.connect() as connection:
        connection.execute(text("CREATE TABLE sample (value INTEGER NOT NULL)"))
        connection.execute(text("INSERT INTO sample (value) VALUES (9)"))
        connection.commit()

    readonly = create_sqlite_read_only_engine(db_path)
    with readonly.connect() as connection:
        assert connection.execute(text("SELECT value FROM sample")).scalar_one() == 9
        with pytest.raises(OperationalError, match="readonly"):
            connection.execute(text("INSERT INTO sample (value) VALUES (10)"))
            connection.commit()
