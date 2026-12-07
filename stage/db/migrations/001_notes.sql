-- Migration 001: the notes example table, with two rows of help text.
-- Do not edit a Migration after it is applied. Make a new Migration with the next number.

CREATE TABLE notes (
    id         INTEGER PRIMARY KEY,
    text       TEXT    NOT NULL,
    done       INTEGER NOT NULL DEFAULT 0,
    created_at TEXT    NOT NULL DEFAULT (datetime('now', 'localtime'))
);

INSERT INTO notes (text) VALUES
    ('這是內建資料庫 app.db 裡的 notes 資料表。'),
    ('請 Agent 執行 uv run db "SELECT * FROM notes"，就能看到這些資料。');
