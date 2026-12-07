"""The one place that opens the project's database, stage/db/app.db (docs/adr/0004).

run() opens a new connection, applies the new Migrations, runs one SQL statement and closes
the connection. The HTTP endpoint and `uv run db` are thin adapters on run().
reset() rebuilds app.db from the Migrations (uv run app --reset-db).
Every failure is a DbError whose text is Chinese and says how to fix the problem.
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
    A change with RETURNING gives all three keys. "changes" in the result means the statement is a change.
    """
    denied = []   # the authorizer actions that the statement tried and the run-time rule refused
    writes = []   # the INSERT, UPDATE and DELETE actions: they make the statement a change
    conn = None
    try:
        conn = connect(stage)
        apply_migrations(conn, stage)
        conn.set_authorizer(lambda action, _table, function, *_: allow_rows_only(action, function, denied, writes))
        cursor = conn.execute(sql, params)
        result = {} if cursor.description is None else {"rows": [dict(row) for row in cursor.fetchall()]}
        if writes or not result:
            result.update(changes=cursor.rowcount, lastId=cursor.lastrowid)
        return result
    except sqlite3.Error as error:
        raise DbError(RUN_TIME_RULE if denied else in_chinese(error)) from error
    finally:
        if conn is not None:
            conn.close()


def reset(*, stage: Path = STAGE) -> None:
    """Delete the database and its side files, then build it again from the Migrations (uv run app --reset-db).

    All rows that are not in a Migration are gone. git can bring the old app.db back.
    """
    main = database_file(stage)
    for path in [main] + [main.with_name(main.name + side) for side in ("-journal", "-wal", "-shm")]:
        try:
            path.unlink(missing_ok=True)
        except PermissionError as error:
            raise DbError(f"不能刪除 {path.name}：它被其他程式開著。"
                          "請關掉外部工具（例如 DB Browser for SQLite）和 uv run app，再試一次。") from error
    run("SELECT 1", stage=stage)


RUN_TIME_RULE = "執行時只能用 SELECT、INSERT、UPDATE、DELETE。要改資料表，請新增 Migration（資料表改動檔）。"

# The authorizer actions of a statement that only reads or changes rows (ADR 0004, "At run time, data only").
WRITE_ACTIONS = {sqlite3.SQLITE_INSERT, sqlite3.SQLITE_UPDATE, sqlite3.SQLITE_DELETE}
ROW_ACTIONS = WRITE_ACTIONS | {sqlite3.SQLITE_SELECT, sqlite3.SQLITE_READ, sqlite3.SQLITE_FUNCTION,
                               sqlite3.SQLITE_RECURSIVE}
# Functions that reach outside the database file. Python does not load extensions, but the rule says it too.
DENIED_FUNCTIONS = {"load_extension", "readfile", "writefile", "edit", "fts3_tokenizer"}


def allow_rows_only(action: int, function: str | None, denied: list, writes: list) -> int:
    if action == sqlite3.SQLITE_FUNCTION and (function or "").lower() in DENIED_FUNCTIONS:
        action = -1   # refused like a statement that is not a row read or change
    if action in ROW_ACTIONS:
        if action in WRITE_ACTIONS:
            writes.append(action)
        return sqlite3.SQLITE_OK
    denied.append(action)
    return sqlite3.SQLITE_DENY


def in_chinese(error: Exception) -> str:
    """SQLite's message as Chinese text that says how to fix the problem."""
    message = str(error)
    for pattern, text in TRANSLATIONS:
        found = re.search(pattern, message)
        if found:
            return text.format(*found.groups())
    return f"SQL 執行失敗。SQLite 的訊息：{message}"


OWN_TRANSACTION = ("Migration 裡不能有 BEGIN、COMMIT 或 END：殼層已經把每一個 Migration 放在自己的 transaction 裡。"
                   "請刪掉這幾行。")

# (SQLite message pattern, Chinese text). {0} is the first group of the pattern.
TRANSLATIONS = [
    (r"one statement at a time",
     "一次只能執行一句 SQL。請把每一句分開執行。"),
    (r"no such table: (\S+)",
     "沒有資料表 {0}。請看 stage/db/migrations/ 裡的 Migration（資料表改動檔），確認資料表的名稱；要新增資料表，請新增 Migration。"),
    (r"no such column: (\S+)",
     "沒有欄位 {0}。請看 stage/db/migrations/ 裡的 Migration（資料表改動檔），確認欄位的名稱；要新增欄位，請新增 Migration。"),
    (r"NOT NULL constraint failed: (\S+)",
     "欄位 {0} 不能是空的（NOT NULL）。請給這個欄位一個值。"),
    (r"UNIQUE constraint failed: (.+)",
     "欄位 {0} 的這個值已經有了，不能重複（UNIQUE）。請換一個值，或改用 UPDATE 修改原來那一筆。"),
    (r"FOREIGN KEY constraint failed",
     "FOREIGN KEY 限制：這筆資料指向的資料不存在，或是還有其他資料指向要刪除的這筆。"
     "請先新增被指向的資料，或先刪除指向它的資料。"),
    (r"file is not a database|database disk image is malformed",
     "app.db 壞了，不是能讀的 SQLite 資料庫。請用 git 救回舊的 stage/db/app.db，"
     "或執行 uv run app --reset-db 依照 Migration（資料表改動檔）重建（資料會清空）。"),
    (r"cannot start a transaction within a transaction|cannot commit - no transaction is active",
     OWN_TRANSACTION),
    (r"database is locked",
     "資料庫被其他程式鎖住了。請在外部工具（例如 DB Browser for SQLite）按儲存（寫入變更），或關掉外部工具，再試一次。"),
]


def connect(stage: Path) -> sqlite3.Connection:
    """A new connection: no WAL, so every finished write is in app.db (ADR 0004); wait up to 5 s for a lock."""
    conn = sqlite3.connect(database_file(stage), timeout=5, isolation_level=None)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA journal_mode = DELETE")
        conn.execute("PRAGMA foreign_keys = ON")
    except sqlite3.Error:
        conn.close()   # an open handle keeps a broken app.db locked on Windows, and --reset-db cannot delete it
        raise
    return conn


def apply_migrations(conn: sqlite3.Connection, stage: Path) -> None:
    """Apply each Migration with a number above user_version, in order, each in its own transaction.

    Each transaction takes the write lock first (BEGIN IMMEDIATE) and reads user_version again,
    so two callers at once (the page and uv run db) apply a Migration only one time.
    Foreign keys are off while a Migration runs, so it can rebuild a table. foreign_key_check runs
    before its commit, so a Migration that leaves a broken reference is not applied.
    """
    found = migrations(stage)
    refuse_same_numbers(found)
    applied = conn.execute("PRAGMA user_version").fetchone()[0]
    pending = [(number, path) for number, path in found if number > applied]
    if not pending:
        return
    conn.execute("PRAGMA foreign_keys = OFF")
    try:
        for number, path in pending:
            try:
                conn.execute("BEGIN IMMEDIATE")
                if conn.execute("PRAGMA user_version").fetchone()[0] >= number:   # another caller applied it
                    conn.execute("COMMIT")
                    continue
                for statement in statements(path.read_text(encoding="utf-8")):
                    conn.execute(statement)   # not executescript: it commits first, and drops the lock
                    if not conn.in_transaction:   # the Migration has its own COMMIT
                        raise DbError(migration_failed(path, OWN_TRANSACTION))
                broken = conn.execute("PRAGMA foreign_key_check").fetchall()
                if broken:
                    raise DbError(migration_failed(path, f"資料表 {broken[0][0]} 有資料指向不存在的資料"
                                                         "（FOREIGN KEY）。請在這個 Migration 裡補上或刪掉這些資料。"))
                conn.execute(f"PRAGMA user_version = {number}")
                conn.execute("COMMIT")
            except sqlite3.Error as error:
                if "database is locked" in str(error):   # not the file's fault: the student saves or closes the tool
                    raise DbError(in_chinese(error)) from error
                raise DbError(migration_failed(path, in_chinese(error))) from error
            finally:
                if conn.in_transaction:
                    conn.execute("ROLLBACK")
    finally:
        conn.execute("PRAGMA foreign_keys = ON")


def statements(script: str) -> list[str]:
    """The statements of a Migration file, one by one. complete_statement knows strings, comments and triggers."""
    found, statement = [], ""
    for piece in script.split(";"):
        statement += piece + ";"
        if sqlite3.complete_statement(statement):
            if statement.strip("; \t\r\n"):
                found.append(statement)
            statement = ""
    if statement.strip("; \t\r\n"):
        found.append(statement)   # an unfinished statement: SQLite gives the error
    return found


def migration_failed(path: Path, reason: str) -> str:
    return (f"Migration（資料表改動檔） {path.name} 套用失敗：{reason}\n"
            f"請修好 stage/db/migrations/{path.name}。修好之前，每一次資料庫呼叫都會停在這裡。")


def refuse_same_numbers(found: list[tuple[int, Path]]) -> None:
    """Two Migrations with one number, often from work on two computers, stop every database call (ADR 0004)."""
    for (number, first), (next_number, second) in zip(found, found[1:]):
        if number == next_number:
            raise DbError(f"兩個 Migration（資料表改動檔）的編號相同：{first.name} 和 {second.name}。"
                          f"請把其中一個還沒套用的檔案改成新的編號（比現在最大的編號再大），資料庫才能再使用。")
