"""The real shell/peas/program.py with small modules in place of the packages of PEAS, for tests/test_peas_program.py.

FAKE_PEAS names the control folder: made.jsonl gets what Agent.create got. The message says what the agent does. A JSON object
{tool, args} asks the tool check, and the answer is its reason, or "可以"."""

import json
import os
import runpy
import sys
import threading
import types
from pathlib import Path

CONTROL = Path(os.environ["FAKE_PEAS"])
PROGRAM = Path(__file__).resolve().parent.parent.parent / "shell" / "peas" / "program.py"


def module(name, **content):
    sys.modules[name] = made = types.ModuleType(name)
    vars(made).update(content)


class TimeoutException(Exception): ...
class TransportError(Exception): ...
class APIConnectionError(Exception): ...
class APITimeoutError(APIConnectionError): ...


class APIStatusError(Exception):
    def __init__(self, status_code, code):
        super().__init__("words that nobody may see")
        self.status_code, self.code = status_code, code


ERRORS = {
    "401": APIStatusError(401, "api_key_expired"), "code": APIStatusError(403, "words that nobody may see"),
    "connect": APIConnectionError(), "wait": APITimeoutError(), "cut": TransportError(), "read": TimeoutException(),
    "budget": RuntimeError("超過預算。請縮短訊息或調高 token_budget。"), "other": RuntimeError("words that nobody may see"),
    "file": PermissionError("words that nobody may see"),
}


class StopSignal:
    def __init__(self):
        self._event = threading.Event()
        self.stop = self._event.set
        self.wait = self._event.wait


class ToolEvent:
    def __init__(self, id, phase, status=None):
        self.id, self.phase, self.name, self.status = id, phase, "use_my_tool", status
        self.args = {"tool_name": "order_snack", "values": {}}


class Tool:
    """A tool of an MCP server, as peas-agent-core has it. Its answer is in answer.txt, and used.jsonl gets its arguments."""
    def __init__(self, name):
        self.name = name

    def invoke(self, args):
        with (CONTROL / "used.jsonl").open("a", encoding="utf-8") as file:
            file.write(json.dumps(args) + "\n")
        return (CONTROL / "answer.txt").read_text(encoding="utf-8")


class Builtin:
    def invoke(self, _args):
        return "可以"


class Agent:
    end_reason = None

    @classmethod
    def create(cls, **given):
        with (CONTROL / "made.jsonl").open("a", encoding="utf-8") as file:
            file.write(json.dumps({key: value for key, value in given.items() if key != "tool_check"}) + "\n")
        made, failed = cls(), CONTROL / "mcp_failed.json"
        made.tool_check = given.get("tool_check")
        made.mcp_failed = json.loads(failed.read_text(encoding="utf-8")) if failed.exists() else {}
        listed = [name for server in given["mcp_servers"].values() for name in server["tools"]]
        made.mcp_missing = {"vans-mcp": ["web_fetch"]} if "web_fetch" in listed else {}
        made.runtime = types.SimpleNamespace(tools={
            **{name: Builtin() for name in given["builtin_tools"]}, **{name: Tool(name) for name in listed if name != "web_fetch"}})
        made.file = given["session_file"] and Path(given["session_file"])
        return made

    def keep(self, *rows):
        if self.file is None:
            return
        self.file.parent.mkdir(parents=True, exist_ok=True)
        with self.file.open("a", encoding="utf-8") as file:
            if not file.tell():
                file.write(json.dumps({"_type": "metadata"}) + "\n")
            file.writelines(json.dumps({"role": role, "content": text}) + "\n" for role, text in rows)

    def chat(self, text, *, image_paths, on_token, on_reasoning, on_tool_event, stop):
        print("a package prints the answer")
        on_reasoning("a thought")
        with (CONTROL / "images.jsonl").open("a", encoding="utf-8") as file:
            file.write(json.dumps(image_paths) + "\n")
        if text in ERRORS:
            raise ERRORS[text]
        if text == "stop":
            on_token("開頭")
            self.end_reason = "stopped" if stop.wait(60) else "done"
            self.keep(("user", text))
            return
        if text.startswith("{"):   # one tool with arguments, as _run_chat_tool of peas-agent-core
            asked = json.loads(text)
            tool = self.runtime.tools.get(asked["tool"])
            on_token(self.tool_check(asked["tool"], asked["args"]) or (str(tool.invoke(asked["args"])) if tool else "可以"))
            self.end_reason = "done"
            return
        if text in self.runtime.tools:
            return self._use(text, on_token)
        rounds = int(text) if text.isdigit() else 0
        for number in range(min(rounds, 10)):
            on_tool_event(ToolEvent(str(number), "start"))
            on_tool_event(ToolEvent(str(number), "end", "ok"))
        on_token("答案")
        self.keep(("user", text), ("assistant", "答案"))
        self.end_reason = "round_limit" if rounds > 10 else "done"

    def _use(self, name, on_token):
        on_token(str(self.runtime.tools[name].invoke({"prompt": "鯨魚", "save_to_device": True})))
        self.end_reason = "done"


module("httpx", TimeoutException=TimeoutException, TransportError=TransportError)
module("openai", APIStatusError=APIStatusError, APITimeoutError=APITimeoutError, APIConnectionError=APIConnectionError)
module("peas_agent_tools", exec_tools=types.SimpleNamespace())   # tests/test_peas_real.py has the real one
module("peas_agent", Agent=Agent, StopSignal=StopSignal, ToolEvent=ToolEvent)
runpy.run_path(str(PROGRAM), run_name="__main__")
