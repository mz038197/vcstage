"""A stand-in for shell/peas/program.py, without the packages of PEAS. It speaks the same protocol through peas_serve.py.

The environment variable FAKE_PEAS names its control folder:
    script.json       {message: [step, ...]}. A message that is not there is said back
    limits.json       {name in small letters: value} for peas_results.py
    load              "fail" or "old": the program cannot start. While the file "slow" exists, it still loads
    programs.jsonl    each program that started: its pid, its words of the command line and its environment
    starts.jsonl      each start that it got
A step is a list: a word and what belongs to it. See STEPS below.
"""

import json
import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parent.parent / "shell" / "peas"))

import peas_protocol as protocol  # noqa: E402
import peas_results  # noqa: E402
import peas_serve  # noqa: E402

CONTROL = Path(os.environ["FAKE_PEAS"])


def note(name, data):
    with (CONTROL / name).open("a", encoding="utf-8") as file:
        file.write(json.dumps(data) + "\n")


def wait_for(reply, name, can_stop=True):
    """Until the test makes this file. True when the student stopped the reply."""
    while not (CONTROL / name).exists():
        if can_stop and reply.stopped:
            return True
        time.sleep(0.01)
    return False


def fail(_reply, category, status=None, code=None):
    raise peas_serve.Failed(category, ConnectionError("words that nobody may see"), status, code)


def child(_reply):
    """Start a program that stays, as a command of the student can."""
    process = subprocess.Popen([sys.executable, "-c", "import os, time; print(os.getpid(), flush=True); time.sleep(120)"],
                               stdout=subprocess.PIPE)
    note("children.jsonl", int(process.stdout.readline()))


def use_tool(reply, server, tool, args):
    """Call a tool of an MCP server that came with the start, as the MCP client of PEAS does, and say the answer."""
    given = reply.start["mcp_servers"].get(server)
    if given is None or tool not in given["tools"]:
        return reply.text(f"沒有 {tool}")
    if (CONTROL / "limits.json").exists():
        for name, value in json.loads((CONTROL / "limits.json").read_text(encoding="utf-8")).items():
            setattr(peas_results, name.upper(), value)
    args = peas_results.arguments(tool, args)
    call = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": tool, "arguments": args}}
    request = urllib.request.Request(given["url"], json.dumps(call).encode(), {
        **given["headers"], "Content-Type": "application/json", "Accept": "application/json, text/event-stream"})
    reply.tool("1", "start", tool, tool_name=args.get("tool_name"))
    try:
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(request, timeout=10) as answer:
            said = json.loads(answer.read())["result"]["content"][0]["text"]
    except OSError as error:
        said = f"error {getattr(error, 'code', '')}"
    reply.tool("1", "end", tool, "ok", tool_name=args.get("tool_name"))
    reply.text(peas_results.after(reply.start, server, tool, said, reply))


STEPS = {   # a true value: the reply was stopped
    "text": lambda reply, text: reply.text(text),
    "thinking": lambda reply: reply.thinking(),
    "tool": lambda reply, call, phase, name, status=None: reply.tool(call, phase, name, status),
    "wait": wait_for,
    "work": lambda reply, name: wait_for(reply, name, can_stop=False),   # as a tool that finishes also after 停止
    "error": fail,
    "bug": lambda reply: 1 / 0,
    "exit": lambda reply, code: os._exit(code),
    "print": lambda reply: (print("words of a package", flush=True), os.system("echo words of a command")) and None,
    "bad": lambda reply: reply._say.__self__._answers.write(b"no JSON\n") and None,
    "child": child,
    "use": use_tool,
    "no_server": lambda reply, server, why: reply.no_server(server, why),
    "no_tools": lambda reply, server, tools: reply.no_tools(server, tools),
}


def answer(start, reply):
    note("starts.jsonl", start)
    reply.start = start
    chat = Path(start["chat_file"])
    script = json.loads((CONTROL / "script.json").read_text(encoding="utf-8")) if (CONTROL / "script.json").exists() else {}
    reason = protocol.DONE
    for word, *more in script.get(start["message"], [["text", "你說："], ["text", start["message"]]]):
        if word == "end":
            reason = more[0]
        elif STEPS[word](reply, *more) is True or reply.stopped:
            reason = protocol.STOPPED
            break
    chat.parent.mkdir(parents=True, exist_ok=True)
    with chat.open("a", encoding="utf-8") as file:   # the real one keeps the chat there too
        file.write(json.dumps({"role": "user", "content": start["message"]}) + "\n")
    return reason


def load():
    note("programs.jsonl", {"pid": os.getpid(), "argv": sys.orig_argv, "env": dict(os.environ)})
    while (CONTROL / "slow").exists():
        time.sleep(0.01)
    how = (CONTROL / "load").read_text(encoding="utf-8") if (CONTROL / "load").exists() else ""
    if how == "fail":
        raise ImportError("words that nobody may see")
    if how == "old":
        protocol.VERSION += 1
    return answer


peas_serve.serve(load)
