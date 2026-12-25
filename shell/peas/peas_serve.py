"""The side of the PEAS program: it takes stdin and stdout, and it runs one answer for each start (peas_protocol.py).

program.py uses it with the real packages, and the stand-in of the tests without them. Only the standard library is here.
"""

from __future__ import annotations

import os
import queue
import signal
import threading
from typing import Callable

import peas_protocol as protocol


class Failed(Exception):
    """The answer did not work, and it is known why. All other exceptions are the category "failed"."""

    def __init__(self, category: str, error: BaseException, status: int | None = None, code: str | None = None):
        super().__init__(category)
        self.fields = {"category": category, "status": status, "code": protocol.a_code(code), "error_type": type(error).__name__}


class Reply:
    """One reply. The answer calls text(), thinking() and tool() from any thread."""

    def __init__(self, id: str, say: Callable[..., None]):
        self.id, self._say = id, say
        self._lock = threading.Lock()
        self._on_stop: Callable[[], None] | None = None
        self.stopped = False

    def text(self, text: str) -> None:
        if text:
            self._say("text", id=self.id, text=text)

    def thinking(self) -> None:
        self._say("thinking", id=self.id)

    def tool(self, call: str, phase: str, tool: str, status: str | None = None, tool_name: str | None = None) -> None:
        self._say("tool", id=self.id, call=call, phase=phase, tool=tool, status=status, tool_name=tool_name)

    def no_server(self, server: str, why: str) -> None:
        self._say("no_server", id=self.id, server=server, why=why)

    def no_tools(self, server: str, tools: list[str]) -> None:
        self._say("no_tools", id=self.id, server=server, tools=tools)

    def connect(self, url: str) -> None:
        self._say("connect", id=self.id, url=url)

    def on_stop(self, callback: Callable[[], None]) -> None:
        """Call it one time when the student stops the reply, also when that was before."""
        with self._lock:
            self._on_stop = callback
            stopped = self.stopped
        if stopped:
            callback()

    def stop(self) -> None:
        with self._lock:
            if self.stopped:
                return
            self.stopped, callback = True, self._on_stop
        if callback:
            callback()


Answer = Callable[[dict, Reply], str]   # (the start, its Reply) -> the reason of the end


class _Program:
    def __init__(self):
        # Before any import of a package. From now on, print() and each child process write into nothing, and nobody can
        # read the key from stdin. os.dup gives handles that no child process gets.
        commands, answers = os.dup(0), os.dup(1)
        nothing = os.open(os.devnull, os.O_RDWR)
        for number in (0, 1, 2):
            os.dup2(nothing, number)
        os.close(nothing)
        self._commands, self._answers = os.fdopen(commands, "rb"), os.fdopen(answers, "wb")
        self._writes = threading.Lock()
        self._replies: dict[str, Reply] = {}
        self._starts: queue.SimpleQueue[tuple[dict, Reply]] = queue.SimpleQueue()

    def say(self, kind: str, **fields) -> None:
        line = protocol.encode(kind, **fields)
        try:
            with self._writes:
                self._answers.write(line)
                self._answers.flush()
        except OSError:   # VCStage is gone
            end_now()

    def listen(self) -> None:
        """It runs in a thread of its own from the start, so the end of VCStage also ends a program that still loads."""
        try:
            for line in self._commands:
                message = protocol.decode(line)
                if message["kind"] == "start":
                    reply = self._replies[message["id"]] = Reply(message["id"], self.say)
                    self._starts.put((message, reply))
                elif message["kind"] == "stop" and (reply := self._replies.get(message["id"])):
                    reply.stop()
        finally:
            end_now()

    def run(self, load: Callable[[], Answer]) -> None:
        threading.Thread(target=self.listen, daemon=True).start()
        try:
            answer = load()
        except BaseException as error:
            self.say("cannot_start", error_type=type(error).__name__)
            end_now()
        self.say("ready", protocol=protocol.VERSION)
        while True:
            threading.Thread(target=self._answer, args=(answer, *self._starts.get()), daemon=True).start()

    def _answer(self, answer: Answer, start: dict, reply: Reply) -> None:
        try:
            end = "end", {"reason": answer(start, reply)}
        except Failed as failed:
            end = "error", failed.fields
        except BaseException as error:
            end = "error", Failed(protocol.FAILED, error).fields
        self._replies.pop(reply.id, None)
        self.say(end[0], id=reply.id, **end[1])


def end_now() -> None:
    """End this program and what it started, without a wait for its threads. On Windows, the job object of VCStage ends the
    processes that it started (shell/process_tree.py)."""
    if os.name != "nt" and os.getpgrp() == os.getpid():
        os.killpg(os.getpgrp(), signal.SIGKILL)
    os._exit(0)


def serve(load: Callable[[], Answer]) -> None:
    """load imports the packages and gives the answer. It never returns: the program ends when stdin ends."""
    _Program().run(load)
