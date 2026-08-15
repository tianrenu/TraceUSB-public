from contextlib import closing
import sqlite3
from pathlib import Path

from app.core.io_paths import io_path

def init_db(db_path: str | Path) -> None:
    path = Path(db_path)
    io_path(path).parent.mkdir(parents=True, exist_ok=True)
    if _has_user_tables(path):
        return

    from app.db.migrations.runner import initialize_current_schema

    initialize_current_schema(path)


def _has_user_tables(db_path: Path) -> bool:
    if not io_path(db_path).exists() or io_path(db_path).stat().st_size == 0:
        return False
    with closing(
        sqlite3.connect(str(io_path(db_path)), check_same_thread=False)
    ) as connection:
        connection.execute("PRAGMA query_only = ON")
        row = connection.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%' LIMIT 1"
        ).fetchone()
    return row is not None
