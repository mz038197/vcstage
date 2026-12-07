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
