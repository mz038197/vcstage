"""The database module: one SQL statement against a project's database (docs/adr/0004).

Each test makes a temporary stage folder with its own Migrations and calls the module.
"""

import shutil
import sqlite3

import pytest

from shell import db


def stage_with(tmp_path, **migrations):
    """A stage folder whose Migrations are the given files, such as m001_notes="CREATE ...". """
    folder = tmp_path / "db" / "migrations"
    folder.mkdir(parents=True, exist_ok=True)
    for name, sql in migrations.items():
        (folder / f"{name[1:]}.sql").write_text(sql, encoding="utf-8")
    return tmp_path


def pragma(stage, name):
    """Read a PRAGMA value from the file itself. At run time the module allows only row reads and changes."""
    conn = sqlite3.connect(db.database_file(stage))
    try:
        return conn.execute(f"PRAGMA {name}").fetchone()[0]
    finally:
        conn.close()


def test_a_new_database_applies_the_migrations_in_order_and_sets_user_version(tmp_path):
    stage = stage_with(tmp_path,
                       m002_add="INSERT INTO t (x) VALUES ('second');",
                       m001_make="CREATE TABLE t (id INTEGER PRIMARY KEY, x TEXT);")
    assert db.run("SELECT x FROM t", stage=stage) == {"rows": [{"x": "second"}]}
    assert pragma(stage, "user_version") == 2


def test_an_existing_database_applies_only_the_new_migrations_and_keeps_its_rows(tmp_path):
    stage = stage_with(tmp_path, m001_make="CREATE TABLE t (id INTEGER PRIMARY KEY, x TEXT);")
    db.run("INSERT INTO t (x) VALUES ('mine')", stage=stage)
    stage_with(tmp_path, m002_more="CREATE TABLE u (id INTEGER PRIMARY KEY);")
    assert db.run("SELECT x FROM t", stage=stage) == {"rows": [{"x": "mine"}]}
    assert db.run("SELECT count(*) AS n FROM u", stage=stage) == {"rows": [{"n": 0}]}
    assert pragma(stage, "user_version") == 2


def test_a_migration_that_adds_a_column_takes_effect_before_the_next_statement(tmp_path):
    stage = stage_with(tmp_path, m001_make="CREATE TABLE t (id INTEGER PRIMARY KEY, x TEXT);")
    db.run("INSERT INTO t (x) VALUES ('old')", stage=stage)
    stage_with(tmp_path, m002_column="ALTER TABLE t ADD COLUMN done INTEGER NOT NULL DEFAULT 0;")
    assert db.run("SELECT x, done FROM t", stage=stage) == {"rows": [{"x": "old", "done": 0}]}


def test_a_change_gives_the_count_of_changed_rows_and_the_last_id(tmp_path):
    stage = stage_with(tmp_path, m001_make="CREATE TABLE t (id INTEGER PRIMARY KEY, x TEXT);")
    assert db.run("INSERT INTO t (x) VALUES ('a')", stage=stage) == {"changes": 1, "lastId": 1}
    assert db.run("INSERT INTO t (x) VALUES ('b')", stage=stage) == {"changes": 1, "lastId": 2}
    assert db.run("UPDATE t SET x = 'c'", stage=stage)["changes"] == 2


def test_parameters_bind_to_the_question_marks_in_order(tmp_path):
    stage = stage_with(tmp_path, m001_make="CREATE TABLE t (id INTEGER PRIMARY KEY, x TEXT, n INTEGER);")
    db.run("INSERT INTO t (x, n) VALUES (?, ?)", ["it's; DROP TABLE t", 7], stage=stage)
    assert db.run("SELECT x, n FROM t WHERE n = ?", [7], stage=stage) == {
        "rows": [{"x": "it's; DROP TABLE t", "n": 7}]}


def test_a_read_with_no_rows_gives_an_empty_list(tmp_path):
    stage = stage_with(tmp_path, m001_make="CREATE TABLE t (id INTEGER PRIMARY KEY, x TEXT);")
    assert db.run("SELECT * FROM t", stage=stage) == {"rows": []}


def test_the_database_file_uses_the_delete_journal_mode(tmp_path):
    stage = stage_with(tmp_path, m001_make="CREATE TABLE t (id INTEGER PRIMARY KEY);")
    db.run("SELECT * FROM t", stage=stage)
    assert pragma(stage, "journal_mode") == "delete"


def test_foreign_keys_are_on_for_each_statement(tmp_path):
    stage = stage_with(tmp_path, m001_make="""
        CREATE TABLE parent (id INTEGER PRIMARY KEY);
        CREATE TABLE child (id INTEGER PRIMARY KEY, parent_id INTEGER REFERENCES parent(id));""")
    with pytest.raises(db.DbError):
        db.run("INSERT INTO child (parent_id) VALUES (99)", stage=stage)


def test_a_migration_can_rebuild_a_table_that_other_tables_point_to(tmp_path):
    stage = stage_with(tmp_path, m001_make="""
        CREATE TABLE parent (id INTEGER PRIMARY KEY);
        CREATE TABLE child (id INTEGER PRIMARY KEY, parent_id INTEGER REFERENCES parent(id));
        INSERT INTO parent (id) VALUES (1);
        INSERT INTO child (parent_id) VALUES (1);""")
    db.run("SELECT * FROM parent", stage=stage)
    stage_with(tmp_path, m002_rebuild="""
        CREATE TABLE parent_new (id INTEGER PRIMARY KEY, name TEXT NOT NULL DEFAULT '');
        INSERT INTO parent_new (id) SELECT id FROM parent;
        DROP TABLE parent;
        ALTER TABLE parent_new RENAME TO parent;""")
    assert db.run("SELECT c.id, p.name FROM child c JOIN parent p ON p.id = c.parent_id", stage=stage) == {
        "rows": [{"id": 1, "name": ""}]}


def test_a_migration_that_leaves_a_broken_foreign_key_is_refused(tmp_path):
    stage = stage_with(tmp_path, m001_make="""
        CREATE TABLE parent (id INTEGER PRIMARY KEY);
        CREATE TABLE child (id INTEGER PRIMARY KEY, parent_id INTEGER REFERENCES parent(id));
        INSERT INTO child (parent_id) VALUES (99);""")
    with pytest.raises(db.DbError):
        db.run("SELECT * FROM child", stage=stage)
    assert pragma(stage, "user_version") == 0


def test_the_template_migrations_make_notes_with_two_help_rows(tmp_path):
    shutil.copytree(db.STAGE / "db" / "migrations", tmp_path / "db" / "migrations")
    rows = db.run("SELECT id, text, done, created_at FROM notes ORDER BY id", stage=tmp_path)["rows"]
    assert [row["id"] for row in rows] == [1, 2]
    assert all(row["text"] and row["done"] == 0 and row["created_at"] for row in rows)


def refused(stage, sql, params=()):
    """The Chinese text of the DbError that run() raises for this statement."""
    with pytest.raises(db.DbError) as error:
        db.run(sql, params, stage=stage)
    return str(error.value)


@pytest.mark.parametrize("sql", [
    "CREATE TABLE u (id INTEGER)",
    "ALTER TABLE t ADD COLUMN y TEXT",
    "DROP TABLE t",
    "CREATE INDEX t_x ON t (x)",
    "PRAGMA user_version = 99",
    "ATTACH DATABASE ':memory:' AS other",
])
def test_a_statement_that_is_not_a_row_read_or_change_is_refused_with_the_migration_text(tmp_path, sql):
    stage = stage_with(tmp_path, m001_make="CREATE TABLE t (id INTEGER PRIMARY KEY, x TEXT);")
    assert "要改資料表，請新增 Migration" in refused(stage, sql)
    assert db.run("SELECT count(*) AS n FROM t", stage=stage) == {"rows": [{"n": 0}]}
    assert pragma(stage, "user_version") == 1


def test_more_than_one_statement_in_a_call_is_refused_and_nothing_runs(tmp_path):
    stage = stage_with(tmp_path, m001_make="CREATE TABLE t (id INTEGER PRIMARY KEY, x TEXT);")
    assert "一次只能執行一句 SQL" in refused(stage, "INSERT INTO t (x) VALUES ('a'); INSERT INTO t (x) VALUES ('b')")
    assert db.run("SELECT count(*) AS n FROM t", stage=stage) == {"rows": [{"n": 0}]}


def shop(tmp_path):
    return stage_with(tmp_path, m001_make="""
        CREATE TABLE menu (id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE);
        CREATE TABLE orders (id INTEGER PRIMARY KEY, menu_id INTEGER NOT NULL REFERENCES menu(id));
        INSERT INTO menu (id, name) VALUES (1, 'tea');
        INSERT INTO orders (menu_id) VALUES (1);""")


@pytest.mark.parametrize("sql, expected", [
    ("SELECT * FROM snacks", ["沒有資料表 snacks", "Migration"]),
    ("SELECT price FROM menu", ["沒有欄位 price", "Migration"]),
    ("INSERT INTO menu (name) VALUES (NULL)", ["menu.name", "不能是空的"]),
    ("INSERT INTO menu (name) VALUES ('tea')", ["menu.name", "已經有了"]),
    ("INSERT INTO orders (menu_id) VALUES (99)", ["FOREIGN KEY", "不存在"]),
    ("DELETE FROM menu WHERE id = 1", ["FOREIGN KEY", "先刪除"]),
])
def test_a_common_sqlite_error_is_explained_in_chinese(tmp_path, sql, expected):
    message = refused(shop(tmp_path), sql)
    for text in expected:
        assert text in message


def test_another_sqlite_error_keeps_the_sqlite_text_after_a_chinese_lead(tmp_path):
    message = refused(shop(tmp_path), "SELEC * FROM menu")
    assert message.startswith("SQL 執行失敗")
    assert 'near "SELEC": syntax error' in message


def test_a_database_that_another_program_locks_gives_the_save_or_close_text(tmp_path):
    stage = shop(tmp_path)
    db.run("SELECT * FROM menu", stage=stage)
    other = sqlite3.connect(db.database_file(stage), isolation_level=None)
    try:
        other.execute("BEGIN EXCLUSIVE")
        message = refused(stage, "SELECT * FROM menu")
    finally:
        other.close()
    assert "其他程式鎖住" in message
    assert "儲存" in message and "關掉" in message


def test_two_migrations_with_the_same_number_stop_every_call_and_name_both_files(tmp_path):
    stage = stage_with(tmp_path, m001_make="CREATE TABLE t (id INTEGER PRIMARY KEY, x TEXT);")
    db.run("INSERT INTO t (x) VALUES ('mine')", stage=stage)
    stage_with(tmp_path, m002_menu="CREATE TABLE menu (id INTEGER PRIMARY KEY);",
               m002_orders="CREATE TABLE orders (id INTEGER PRIMARY KEY);")
    for sql in ["SELECT * FROM t", "INSERT INTO t (x) VALUES ('more')"]:
        message = refused(stage, sql)
        assert "編號相同" in message
        assert "002_menu.sql" in message and "002_orders.sql" in message
    assert pragma(stage, "user_version") == 1
    (tmp_path / "db" / "migrations" / "002_orders.sql").rename(tmp_path / "db" / "migrations" / "003_orders.sql")
    assert db.run("SELECT x FROM t", stage=stage) == {"rows": [{"x": "mine"}]}


def test_a_failed_migration_stops_at_that_file_and_every_call_gives_its_error_until_it_is_fixed(tmp_path):
    stage = stage_with(tmp_path, m001_make="CREATE TABLE t (id INTEGER PRIMARY KEY, x TEXT);",
                       m002_broken="ALTER TABLE missing ADD COLUMN y TEXT;",
                       m003_after="CREATE TABLE u (id INTEGER PRIMARY KEY);")
    first = refused(stage, "SELECT * FROM t")
    assert "002_broken.sql" in first and "沒有資料表 missing" in first
    assert refused(stage, "SELECT * FROM t") == first
    assert pragma(stage, "user_version") == 1
    stage_with(tmp_path, m002_broken="ALTER TABLE t ADD COLUMN y TEXT;")
    assert db.run("SELECT count(*) AS n FROM u", stage=stage) == {"rows": [{"n": 0}]}
    assert pragma(stage, "user_version") == 3


def test_reset_deletes_the_rows_and_the_side_files_and_makes_the_tables_again(tmp_path):
    stage = stage_with(tmp_path, m001_make="""
        CREATE TABLE t (id INTEGER PRIMARY KEY, x TEXT);
        INSERT INTO t (x) VALUES ('from the migration');""")
    db.run("INSERT INTO t (x) VALUES ('mine')", stage=stage)
    side = db.database_file(stage).with_name("app.db-journal")
    side.write_bytes(b"left by a crash")
    db.reset(stage=stage)
    assert not side.exists()
    assert pragma(stage, "user_version") == 1
    assert db.run("SELECT x FROM t", stage=stage) == {"rows": [{"x": "from the migration"}]}


def test_reset_of_a_broken_database_file_rebuilds_it(tmp_path):
    stage = stage_with(tmp_path, m001_make="CREATE TABLE t (id INTEGER PRIMARY KEY);")
    db.database_file(stage).write_bytes(b"not a database")
    assert "--reset-db" in refused(stage, "SELECT * FROM t")
    db.reset(stage=stage)
    assert db.run("SELECT * FROM t", stage=stage) == {"rows": []}


def test_two_callers_at_once_apply_a_new_migration_once_and_both_succeed(tmp_path):
    """The page and `uv run db` after a git pull: both see the new Migration, only one applies it."""
    import threading

    stage = stage_with(tmp_path, m001_make="CREATE TABLE t (id INTEGER PRIMARY KEY, x TEXT);"
                                           "INSERT INTO t (x) VALUES ('once');")
    holder = sqlite3.connect(db.database_file(stage), isolation_level=None)
    holder.execute("BEGIN IMMEDIATE")   # both callers read user_version 0, then wait for the write lock
    results, errors = [], []

    def call():
        try:
            results.append(db.run("SELECT x FROM t", stage=stage))
        except db.DbError as error:
            errors.append(str(error))

    callers = [threading.Thread(target=call) for _ in range(2)]
    for caller in callers:
        caller.start()
    threading.Event().wait(0.5)
    holder.execute("ROLLBACK")
    holder.close()
    for caller in callers:
        caller.join()
    assert errors == []
    assert results == [{"rows": [{"x": "once"}]}] * 2


def test_a_change_with_returning_gives_the_rows_and_the_count(tmp_path):
    stage = stage_with(tmp_path, m001_make="CREATE TABLE t (id INTEGER PRIMARY KEY, x TEXT);")
    assert db.run("INSERT INTO t (x) VALUES ('a') RETURNING id, x", stage=stage) == {
        "rows": [{"id": 1, "x": "a"}], "changes": 1, "lastId": 1}


@pytest.mark.parametrize("sql", ["SELECT load_extension('evil')", "SELECT LOAD_EXTENSION('evil', 'init')"])
def test_a_function_that_reaches_outside_the_database_is_refused(tmp_path, sql):
    stage = stage_with(tmp_path, m001_make="CREATE TABLE t (id INTEGER PRIMARY KEY);")
    assert refused(stage, sql) == db.RUN_TIME_RULE


def test_a_normal_function_is_allowed(tmp_path):
    stage = stage_with(tmp_path, m001_make="CREATE TABLE t (id INTEGER PRIMARY KEY);")
    assert db.run("SELECT abs(-2) AS n, upper('a') AS u", stage=stage) == {"rows": [{"n": 2, "u": "A"}]}


@pytest.mark.parametrize("script", ["BEGIN; CREATE TABLE t (id INTEGER); COMMIT;",
                                    "CREATE TABLE t (id INTEGER); COMMIT;"])
def test_a_migration_with_its_own_begin_or_commit_says_to_remove_them(tmp_path, script):
    stage = stage_with(tmp_path, m001_make=script)
    message = refused(stage, "SELECT 1")
    assert "001_make.sql" in message
    assert "BEGIN" in message and "COMMIT" in message and "刪掉" in message


def test_a_migration_error_names_the_migration_with_its_chinese_name_first(tmp_path):
    stage = stage_with(tmp_path, m001_broken="ALTER TABLE missing ADD COLUMN y TEXT;")
    assert refused(stage, "SELECT 1").startswith("Migration（資料表改動檔） 001_broken.sql")
    stage_with(tmp_path, m001_other="CREATE TABLE u (id INTEGER);")
    assert refused(stage, "SELECT 1").startswith("兩個 Migration（資料表改動檔）")
    assert "Migration（資料表改動檔）" in refused(stage_with(tmp_path / "x", m001_t="CREATE TABLE t (id INTEGER);"),
                                            "SELECT * FROM snacks")
