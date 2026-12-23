"""uv run --no-sync python -m shell.agent: the agents of this project, for the Coding Agent (docs/adr/0010).

    status [file]            the state of each agent, and which page asks it
    list [words]             the agents of the Space
    use <number> "<name>"    a name of the pages gets an agent of the Space
    send <file>              make or update the agent of agents/<file>.md
    delete <file>            only open the window: the student decides

It asks the running VCStage, because only VCStage has the login. The port and the code are in .vcstage/agent.key.
It prints one JSON object in UTF-8, also after an error. Exit code: 0 done, 1 not done, 2 a wrong command, 3 the
student must choose in VCStage. It never waits for the student.
It is not a project script: Windows locks the .exe of an open script, and then `uv run app` cannot install again.
This file must not import server.py: that reads .env. It also does not use the proxy of the system.
"""

from __future__ import annotations

import http.client
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONNECT_SECONDS, ANSWER_SECONDS = 10, 180
RUN = "uv run --no-sync python -m shell.agent"
USAGE = f"指令寫錯了。可以用的有：{RUN} status [檔名]、list [要找的字]、use <編號> \"<名字>\"、send <檔名>、delete <檔名>。"
NOT_OPEN = "VCStage 沒有開。請學生執行 uv run app，再登入。"
NOT_REACHED = ("連不到 VCStage。它可能剛關掉，或你的環境不能連到 127.0.0.1。"
               "請學生在「連線設定」第 2 步按那個 agent 的名字，再按視窗裡的按鈕。")
NO_ANSWER = "還沒有結果。請先執行 status，不要馬上再送一次。"


def main(argv: list[str] | None = None, root: Path = ROOT, seconds: float = ANSWER_SECONDS) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")   # a pipe on Windows is not UTF-8 by default
    command = read_command(sys.argv[1:] if argv is None else argv)
    answer = ask(root, *command, seconds) if command else failure("wrong_command", USAGE)
    print(json.dumps(answer, ensure_ascii=False))
    if command is None:
        return 2
    return 0 if answer["ok"] is True else 3 if answer.get("code") == "waiting" else 1


def read_command(words: list[str]) -> tuple[str, dict] | None:
    """The name of the command and what VCStage gets, or None when the command is wrong."""
    name, given = (words[0], [word.strip() for word in words[1:]]) if words else ("", [])
    if name == "list" and not any(word.startswith("-") for word in given):
        return name, {"search": " ".join(given)}
    if name == "status" and not given:
        return name, {}
    if name in ("status", "send", "delete") and len(given) == 1 and file_name(given[0]):
        return name, {"file": file_name(given[0])}
    if name == "use" and len(given) == 2 and given[0].isascii() and given[0].isdigit() and given[1]:
        return name, {"agent_id": int(given[0]), "name": given[1]}
    return None


def file_name(text: str) -> str:
    """pirate_shop, also from agents/pirate_shop.md. VCStage checks the name."""
    return "" if text.startswith("-") else text.replace("\\", "/").removeprefix("./").removeprefix("agents/").removesuffix(".md")


def ask(root: Path, name: str, given: dict, seconds: float) -> dict:
    try:
        note = json.loads((root / ".vcstage" / "agent.key").read_text(encoding="utf-8"))
        port, headers = int(note["port"]), {"X-VCStage-Code": note["code"], "Content-Type": "application/json"}
    except (OSError, ValueError, KeyError, TypeError):
        return failure("not_open", NOT_OPEN)
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=CONNECT_SECONDS)   # it knows no proxy
    try:
        try:
            connection.connect()
        except (OSError, OverflowError):
            return failure("not_reached", NOT_REACHED)
        connection.sock.settimeout(seconds)
        try:
            connection.request("POST", f"/command/{name}", json.dumps(given), headers)
            response = connection.getresponse()
            status, body = response.status, response.read()
        except OSError:   # too late, or VCStage closed. Nobody knows if the work is done
            return failure("no_answer", NO_ANSWER)
        except http.client.HTTPException:   # another program has the port of an old agent.key
            return failure("not_open", NOT_OPEN)
    finally:
        connection.close()
    if status >= 500:
        return failure("no_answer", NO_ANSWER)
    try:
        answer = json.loads(body)
    except ValueError:
        answer = None
    if status != 200 or not isinstance(answer, dict) or "ok" not in answer:   # not the VCStage of this agent.key
        return failure("not_open", NOT_OPEN)
    return answer


def failure(code: str, message: str) -> dict:
    return {"ok": False, "code": code, "message": message}


if __name__ == "__main__":
    sys.exit(main())
