"""A data change in app.db updates the stage with no reload of the page (docs/adr/0004).

The stage file watcher must ignore app.db, and the database watcher must see each change.
"""

import sqlite3

import pytest
from fastapi.testclient import TestClient

from shell import server


@pytest.fixture
def stage(tmp_path, monkeypatch):
    """A temporary stage folder with one page and the notes Migration."""
    folder = tmp_path / "db" / "migrations"
    folder.mkdir(parents=True)
    (folder / "001_notes.sql").write_text(
        "CREATE TABLE notes (id INTEGER PRIMARY KEY, text TEXT NOT NULL);", encoding="utf-8")
    (tmp_path / "index.html").write_text("<p>舞台</p>", encoding="utf-8")
    monkeypatch.setattr(server, "STAGE", tmp_path)
    return tmp_path


def add_note(client, text):
    response = client.post("/api/db/sql", json={"sql": "INSERT INTO notes (text) VALUES (?)", "params": [text]})
    assert response.status_code == 200


def test_a_database_write_does_not_reload_the_stage(stage):
    client = TestClient(server.app)
    add_note(client, "第一筆")   # makes app.db and its tables
    before = client.post("/api/stage/check").json()["version"]

    add_note(client, "第二筆")

    assert client.post("/api/stage/check").json()["version"] == before


def test_a_page_file_change_still_reloads_the_stage(stage):
    client = TestClient(server.app)
    before = client.post("/api/stage/check").json()["version"]

    (stage / "index.html").write_text("<p>新的舞台</p>", encoding="utf-8")

    assert client.post("/api/stage/check").json()["version"] > before


def test_an_outside_tool_write_is_a_database_change(stage):
    client = TestClient(server.app)
    add_note(client, "第一筆")
    before = server.check_db()

    with sqlite3.connect(stage / "db" / "app.db") as conn:   # like DB Browser for SQLite
        conn.execute("INSERT INTO notes (text) VALUES ('外部工具')")
    conn.close()

    assert server.check_db() > before


def test_no_write_is_no_database_change(stage):
    client = TestClient(server.app)
    add_note(client, "第一筆")
    before = server.check_db()

    client.post("/api/db/sql", json={"sql": "SELECT * FROM notes"})

    assert server.check_db() == before


def test_a_mock_reply_adds_a_note(stage, monkeypatch):
    from shell import db, mock
    monkeypatch.setattr(db, "STAGE", stage)
    client = mock.MockClient("http://mock.local")
    client.login("a@b.c", "x")
    session = client.create_session(1, 11, "測試")
    monkeypatch.setattr(mock.time, "sleep", lambda _s: None)

    "".join(client.run_sse(1, 11, session, "幫我加一筆"))

    rows = db.run("SELECT text FROM notes", stage=stage)["rows"]
    assert len(rows) == 1
    assert "幫我加一筆" in rows[0]["text"]


def test_a_write_with_returning_sends_db_change_at_once(stage):
    client = TestClient(server.app)
    add_note(client, "第一筆")
    before = server.DB_VERSION

    response = client.post("/api/db/sql", json={"sql": "INSERT INTO notes (text) VALUES (?) RETURNING id",
                                                 "params": ["第二筆"]})

    assert response.json()["rows"] == [{"id": 2}]
    assert server.DB_VERSION > before


def test_a_file_next_to_app_db_that_is_not_a_side_file_reloads_the_stage(stage):
    client = TestClient(server.app)
    add_note(client, "第一筆")
    before = client.post("/api/stage/check").json()["version"]

    (stage / "db" / "app.db.notes.txt").write_text("備份說明", encoding="utf-8")

    assert client.post("/api/stage/check").json()["version"] > before
