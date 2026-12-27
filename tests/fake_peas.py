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
    params = {"name": tool, "arguments": peas_results.arguments(tool, args)}   # the chat file keeps what the model wrote
    call = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": params}
    request = urllib.request.Request(given["url"], json.dumps(call).encode(), {
        **given["headers"], "Content-Type": "application/json", "Accept": "application/json, text/event-stream"})
    reply.tool("1", "start", tool, tool_name=args.get("tool_name"))
    try:
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(request, timeout=10) as answer:
            content = json.loads(answer.read())["result"]["content"]
        said = "\n".join(one["text"] if one["type"] == "text" else f"[{one['type']}: {one['mimeType']}]" for one in content)
    except OSError as error:
        said = f"error {getattr(error, 'code', '')}"
    reply.tool("1", "end", tool, "ok", tool_name=args.get("tool_name"))
    said = peas_results.after(reply.start, server, tool, said, reply)
    reply.used.append((tool, args, said))
    reply.text(said)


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


def keep(chat, rows):
    """The chat file of peas-agent-core 9f7e741 (save_session_jsonl): each time the whole file, first the metadata, then all messages."""
    before = chat.read_text(encoding="utf-8").splitlines()[1:] if chat.exists() else []
    lines = [json.dumps({"_type": "metadata", "last_consolidated": 0, "long_term_memory": False}), *before,
             *(json.dumps(row, ensure_ascii=False) for row in rows)]
    chat.parent.mkdir(parents=True, exist_ok=True)
    part = chat.with_name(chat.name + ".tmp")
    part.write_text("\n".join(lines) + "\n", encoding="utf-8")
    os.replace(part, chat)


def user_row(message, images):
    """As peas-agent-core b7c926a: one image has fields of its own."""
    kinds = {".jpg": "image/jpeg", ".png": "image/png", ".webp": "image/webp"}
    found = [{"path": path, "media_type": kinds[Path(path).suffix]} for path in images]
    more = {"images": found} if len(found) > 1 else {"image_path": found[0]["path"], "media_type": found[0]["media_type"]} if found else {}
    return {"role": "user", "content": message, **more}


def rows_of(message, images, steps, reason, used):
    """What the agent remembers of a reply: all, but no text that a stop cut off.
    used: (tool, args, result) of each "use" that got to a server."""
    used = iter(used)
    rows, text = [user_row(message, images)], ""
    for word, *more in steps:
        if word == "text":
            text += more[0]
        elif word == "tool" and more[1] == "start":
            rows.append({"role": "assistant", "content": text, "tool_calls": [{"name": more[2], "args": {}, "id": more[0]}]})
            text = ""
        elif word == "use":
            tool, args, said = next(used, (None, None, None))
            if tool is None:   # the agent does not have it
                continue
            rows.append({"role": "assistant", "content": text, "tool_calls": [{"name": tool, "args": args, "id": "1"}]})
            rows.append({"role": "tool", "content": said, "tool_call_id": "1", "name": tool})
            text = said
        elif word == "tool":
            rows.append({"role": "tool", "content": "a result", "tool_call_id": more[0], "name": more[2]})
    return rows if reason == protocol.STOPPED else [*rows, {"role": "assistant", "content": text}]


def answer(start, reply):
    note("starts.jsonl", start)
    reply.start, reply.used = start, []
    script = json.loads((CONTROL / "script.json").read_text(encoding="utf-8")) if (CONTROL / "script.json").exists() else {}
    reason, done = protocol.DONE, []
    for word, *more in script.get(start["message"], [["text", "你說："], ["text", start["message"]]]):
        if word == "end":
            reason = more[0]
        elif STEPS[word](reply, *more) is True or reply.stopped:
            reason = protocol.STOPPED
            break
        done.append([word, *more])
    if start["chat_file"] is not None:
        keep(Path(start["chat_file"]), rows_of(start["message"], start["images"], done, reason, reply.used))
    if start["message"] == "存好就結束":   # it ends between the save and its last word to VCStage
        os._exit(7)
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
