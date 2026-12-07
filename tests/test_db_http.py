"""POST /api/db/sql: the HTTP door to the database module, used by the stage's db.js (docs/adr/0004)."""

import pytest
from fastapi.testclient import TestClient

from shell import server


@pytest.fixture
def client(tmp_path, monkeypatch):
    """A client whose stage is a temporary folder with one Migration."""
    folder = tmp_path / "db" / "migrations"
    folder.mkdir(parents=True)
    (folder / "001_notes.sql").write_text(
        "CREATE TABLE notes (id INTEGER PRIMARY KEY, text TEXT NOT NULL);"
        "INSERT INTO notes (text) VALUES ('第一筆');", encoding="utf-8")
    monkeypatch.setattr(server, "STAGE", tmp_path)
    return TestClient(server.app)


def test_a_read_returns_200_and_the_rows(client):
    response = client.post("/api/db/sql", json={"sql": "SELECT id, text FROM notes WHERE id = ?", "params": [1]})
    assert response.status_code == 200
    assert response.json() == {"rows": [{"id": 1, "text": "第一筆"}]}


def test_an_error_returns_400_with_the_detail_and_the_sql(client):
    response = client.post("/api/db/sql", json={"sql": "SELECT * FROM no_table"})
    assert response.status_code == 400
    body = response.json()
    assert "no_table" in body["detail"]
    assert body["sql"] == "SELECT * FROM no_table"
