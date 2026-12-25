"""What the PEAS program does with the answer of a tool of vans-mcp, before the model gets it (docs/adr/0014).

program.py uses it with the real packages, and the stand-in of the tests without them. Only the standard library is here.
"""

from __future__ import annotations

import json


def after(server: dict, text: str, reply) -> str:
    """The text for the model. server: the MCP server of the start that has the tool. reply: a peas_serve.Reply."""
    url = connect_url(text)
    if url:   # the student gets it on the screen: a model can write a long address wrong
        reply.connect(url)
    return text


def connect_url(text: str) -> str | None:
    """Where the student links Google or Discord. Each tool that needs one of them gives it, also when the link does not work any more."""
    try:
        found = json.loads(text)
    except (ValueError, RecursionError):
        return None
    url = found.get("connect_url") if isinstance(found, dict) else None
    return url if isinstance(url, str) else None
