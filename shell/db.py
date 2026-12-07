"""The one place that opens the project's database, stage/db/app.db (docs/adr/0004).

run() opens a new connection, applies the new Migrations, runs one SQL statement and closes
the connection. The HTTP endpoint and `uv run db` are thin adapters on run().
"""

import re
import sqlite3
from pathlib import Path

STAGE = Path(__file__).resolve().parent.parent / "stage"


class DbError(Exception):
    """A statement or a Migration failed. The message is the text to show to the student or the agent."""


def database_file(stage: Path = STAGE) -> Path:
    return stage / "db" / "app.db"


def migrations(stage: Path = STAGE) -> list[tuple[int, Path]]:
    """The Migration files as (number, path), in number order. The number is the leading digits of the name."""
    found = []
    for path in (stage / "db" / "migrations").glob("*.sql"):
        number = re.match(r"\d+", path.name)
        if number:
            found.append((int(number.group()), path))
    return sorted(found)


def run(sql: str, params=(), *, stage: Path = STAGE) -> dict:
    """Run one SQL statement with ? parameters against the stage's database.

    A read gives {"rows": [{column: value}, ...]}. A change gives {"changes": n, "lastId": id}.
    """
    conn = connect(stage)
    try:
        apply_migrations(conn, stage)
        try:
            cursor = conn.execute(sql, params)
        except sqlite3.Error as error:
            raise DbError(str(error)) from error
        if cursor.description is None:   # a statement with no result columns changed rows
            return {"changes": cursor.rowcount, "lastId": cursor.lastrowid}
        return {"rows": [dict(row) for row in cursor.fetchall()]}
    finally:
        conn.close()


def connect(stage: Path) -> sqlite3.Connection:
    """A new connection: no WAL, so every finished write is in app.db (ADR 0004); wait up to 5 s for a lock."""
    conn = sqlite3.connect(database_file(stage), timeout=5, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode = DELETE")
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def apply_migrations(conn: sqlite3.Connection, stage: Path) -> None:
    """Apply each Migration with a number above user_version, in order, each in its own transaction.

    Foreign keys are off while a Migration runs, so it can rebuild a table. foreign_key_check runs
    before its commit, so a Migration that leaves a broken reference is not applied.
    """
    applied = conn.execute("PRAGMA user_version").fetchone()[0]
    pending = [(number, path) for number, path in migrations(stage) if number > applied]
    if not pending:
        return
    conn.execute("PRAGMA foreign_keys = OFF")
    try:
        for number, path in pending:
            try:
                conn.executescript("BEGIN;\n" + path.read_text(encoding="utf-8") + "\n;")
                broken = conn.execute("PRAGMA foreign_key_check").fetchall()
                if broken:
                    raise DbError(f"Migration {path.name}: foreign key check failed in table {broken[0][0]}")
                conn.execute(f"PRAGMA user_version = {number}")
                conn.execute("COMMIT")
            except sqlite3.Error as error:
                raise DbError(f"Migration {path.name}: {error}") from error
            finally:
                if conn.in_transaction:
                    conn.execute("ROLLBACK")
    finally:
        conn.execute("PRAGMA foreign_keys = ON")
