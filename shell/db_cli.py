"""uv run db "SQL" param1 param2 ... : the command line door to the database (docs/adr/0004).

A thin adapter on shell.db.run(). The parameters bind to the ? marks in order.
A read prints one JSON object for each row, at most MAX_ROWS rows, then the row count.
A change prints {"changes": n, "lastId": id}. A change with RETURNING prints its rows like a read.
An error prints its text and the SQL to stderr and exits with 1.
The agents run it as `uv run --no-sync db ...`: see docs/adr/0004 for why.
"""

import json
import sys
from pathlib import Path

from shell import db

MAX_ROWS = 200   # VansPod cuts long tool output; the agent can ask again with LIMIT / OFFSET


def main(argv: list[str] | None = None, *, stage: Path = db.STAGE) -> int:
    args = sys.argv[1:] if argv is None else argv
    if not args:
        print('用法：uv run --no-sync db "SQL" 參數1 參數2 ...', file=sys.stderr)
        return 2
    for stream in (sys.stdout, sys.stderr):   # a pipe on Windows is not UTF-8 by default
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    try:
        result = db.run(args[0], args[1:], stage=stage)
    except db.DbError as error:
        print(f"{error}\nSQL：{args[0]}", file=sys.stderr)
        return 1
    if "rows" not in result:
        print(json.dumps(result))
        return 0
    rows = result["rows"]
    for row in rows[:MAX_ROWS]:
        print(json.dumps(row, ensure_ascii=False))
    print(f"共 {len(rows)} 筆" + (f"，只印出前 {MAX_ROWS} 筆" if len(rows) > MAX_ROWS else ""))
    return 0


def entry() -> None:
    """The project script `db` in pyproject.toml."""
    sys.exit(main())
