"""What VCStage and the PEAS program say to each other through stdin and stdout (docs/adr/0014).

This is the only description of it. VCStage and the program both import this file. The program runs in the Python environment
of PEAS, so only the standard library is here, and it works with each Python that VCStage allows.

One JSON object is one line, and b"\\n" ends it. "kind" says what it is. A field that is not in FIELDS may come too.

    to the program    start {...}, stop {id}
    to VCStage        first ready {protocol} or cannot_start {error_type}, then for each start:
                      no_server, no_tools, connect, text, thinking and tool in any number, and one end {reason} or error {category, status, code, error_type}

id names one reply. Several replies can run at the same time. An error never has the words of an exception, because these can
have anything in them: VCStage makes the text for the student from the category, the status and the code.
"""

from __future__ import annotations

import json
import re

VERSION = 7   # change it with each change that the other side must know. An update of VCStage can bring a new program
NONE = type(None)
FIELDS = {
    # chat_file: the program keeps the chat there. None: it keeps nothing. workspace: a folder that only PEAS uses.
    # project: the folder of the student
    "start": {"id": str, "chat_file": (str, NONE), "workspace": str, "project": str, "instructions": str, "message": str,
              # images: the files of the 圖片 of this message, from the project folder. max_images: how many of the newest ones
              # of the whole chat the model gets
              "images": list, "max_images": int,
              "max_tool_rounds": int, "model": dict,   # model: {url, name, key}
              "mcp_servers": dict,   # name: {url, headers, tools}. tools: the only ones that the agent gets
              "builtin_tools": list,   # names of tools of peas-agent-core. The file tools have the limits of peas_files.py
              "file_limit": str},   # what the file tools can use. A start without it is refused: it never means "no limit"
    "stop": {"id": str},
    "ready": {"protocol": int},
    "cannot_start": {"error_type": str},
    "text": {"id": str, "text": str},
    "thinking": {"id": str},
    # call: the same for the start and the end of one use of a tool. status: how it ended
    # tool_name: which 我的工具, when tool is use_my_tool
    "tool": {"id": str, "call": str, "phase": str, "tool": str, "status": (str, NONE), "tool_name": (str, NONE)},
    # An MCP server of the start that the agent cannot use. The reply goes on. why: a text of peas-agent-mcp, never of a server
    "no_server": {"id": str, "server": str, "why": str},
    # Names of the list "tools" that the server does not have
    "no_tools": {"id": str, "server": str, "tools": list},
    # A tool gave this address, where the student links Google or Discord. VCStage checks it: a server wrote it
    "connect": {"id": str, "url": str},
    "end": {"id": str, "reason": str},
    "error": {"id": str, "category": str, "status": (int, NONE), "code": (str, NONE), "error_type": str},
}
VANS_MCP = "vans-mcp"   # its name in mcp_servers. The program looks at the answers of its tools (peas_results.py)
MODEL = {"url": str, "name": str, "key": str}
MCP_SERVER = {"url": str, "headers": dict, "tools": list}
DONE, STOPPED, ROUND_LIMIT = "done", "stopped", "round_limit"   # reason
# category. REFUSED: the router answered with an error, and status and code say which one
REFUSED, NETWORK, TIMEOUT, TOO_LONG, NOT_SAVED, FAILED = "refused", "network", "timeout", "too_long", "not_saved", "failed"
# file_limit. ONLY_SKILLS: they only read, and only in .peas/skills/. PROJECT: the student agreed to 讀寫檔案
ONLY_SKILLS, PROJECT = "only_skills", "project"
CHOICES = {("start", "file_limit"): (ONLY_SKILLS, PROJECT), ("end", "reason"): (DONE, STOPPED, ROUND_LIMIT),
           ("tool", "phase"): ("start", "end"), ("error", "category"): (REFUSED, NETWORK, TIMEOUT, TOO_LONG, NOT_SAVED, FAILED)}


def encode(kind: str, **fields) -> bytes:
    """One line. ASCII, so no line end and no broken letter of a text can get into it."""
    message = {"kind": kind, **fields}
    _check(message)
    return json.dumps(message).encode("ascii") + b"\n"


def decode(line: bytes) -> dict:
    """The message of one line, or a ValueError without its content: a start has the key in it."""
    try:
        message = json.loads(line)
    except (ValueError, RecursionError):
        raise ValueError("not JSON") from None
    if not isinstance(message, dict):
        raise ValueError("not an object")
    _check(message)
    return message


def a_code(code) -> str | None:
    """The code of a refusal, when it is a short word. The other side of the network can write anything there."""
    return code if isinstance(code, str) and re.fullmatch(r"[A-Za-z0-9_.-]{1,64}", code) else None


def _check(message: dict) -> None:
    kind = message.get("kind")
    if not isinstance(kind, str) or kind not in FIELDS:
        raise ValueError("unknown kind")
    _check_fields(kind, message, FIELDS[kind])
    if kind == "start":
        _check_fields("model", message["model"], MODEL)
        if not all(isinstance(path, str) for path in message["images"]):
            raise ValueError("images")
        for server in message["mcp_servers"].values():
            if not isinstance(server, dict):
                raise ValueError("mcp_servers")
            _check_fields("mcp_servers", server, MCP_SERVER)
    for (of_kind, name), choices in CHOICES.items():
        if of_kind == kind and message[name] not in choices:
            raise ValueError(f"{kind}: {name}")


def _check_fields(what: str, given: dict, fields: dict) -> None:
    for name, kind in fields.items():
        if name not in given or not isinstance(given[name], kind):
            raise ValueError(f"{what}: {name}")
