"""uv run db "SQL" params... : the command line door to the database module (docs/adr/0004)."""

import json

from shell import db_cli


def stage_with_table(tmp_path, rows):
    folder = tmp_path / "db" / "migrations"
    folder.mkdir(parents=True)
    values = ", ".join(f"('n{i}')" for i in range(1, rows + 1))
    (folder / "001_t.sql").write_text(
        "CREATE TABLE t (id INTEGER PRIMARY KEY, x TEXT);" + (f"INSERT INTO t (x) VALUES {values};" if rows else ""),
        encoding="utf-8")
    return tmp_path


def test_a_read_prints_one_json_line_for_each_row_then_the_count(tmp_path, capsys):
    stage = stage_with_table(tmp_path, 2)
    assert db_cli.main(["SELECT id, x FROM t WHERE id >= ?", "1"], stage=stage) == 0
    lines = capsys.readouterr().out.splitlines()
    assert [json.loads(line) for line in lines[:2]] == [{"id": 1, "x": "n1"}, {"id": 2, "x": "n2"}]
    assert lines[2:] == ["共 2 筆"]


def test_a_read_prints_at_most_200_rows(tmp_path, capsys):
    stage = stage_with_table(tmp_path, 205)
    assert db_cli.main(["SELECT * FROM t"], stage=stage) == 0
    lines = capsys.readouterr().out.splitlines()
    assert len(lines) == 201
    assert json.loads(lines[199]) == {"id": 200, "x": "n200"}
    assert lines[200] == "共 205 筆，只印出前 200 筆"


def test_a_change_prints_the_count_and_the_last_id(tmp_path, capsys):
    stage = stage_with_table(tmp_path, 0)
    assert db_cli.main(["INSERT INTO t (x) VALUES (?)", "新的一筆"], stage=stage) == 0
    assert json.loads(capsys.readouterr().out) == {"changes": 1, "lastId": 1}


def test_an_error_prints_the_message_and_exits_with_a_non_zero_code(tmp_path, capsys):
    stage = stage_with_table(tmp_path, 0)
    assert db_cli.main(["SELECT * FROM no_table"], stage=stage) != 0
    assert "no_table" in capsys.readouterr().err


def test_an_error_also_prints_the_sql(tmp_path, capsys):
    stage = stage_with_table(tmp_path, 0)
    assert db_cli.main(["SELECT * FROM no_table WHERE id = ?", "1"], stage=stage) == 1
    err = capsys.readouterr().err
    assert "沒有資料表 no_table" in err
    assert "SQL：SELECT * FROM no_table WHERE id = ?" in err
