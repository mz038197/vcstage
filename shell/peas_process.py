"""One running PEAS program (docs/adr/0014): VCStage talks to it only through its stdin and stdout, as shell/peas/peas_protocol.py
says. It opens no port. The key goes only through stdin, so it is not in the command line, the environment or a file.

This module knows no Session and has no text for the student: shell/peas_client.py does that.
"""

from __future__ import annotations

import queue
import threading
import time
from pathlib import Path
from typing import Callable

from . import process_tree
from .peas import peas_protocol as protocol

START_SECONDS = 180   # until the program is ready. On a slow computer, the first import of the packages takes long
STOP_SECONDS = 10     # after 停止, for a reply that no tool holds
EXIT_SECONDS = 1      # for the exit code of a program that ends by itself

# The program ended before the end of the reply: {"kind": GONE, "why": ..., "code": the exit code or the error_type}
GONE = "gone"
ENDED, NOT_STARTED, TOO_SLOW, OTHER_VERSION, HANGS, CLOSED = "ended", "not_started", "too_slow", "other_version", "hangs", "closed"

Hear = Callable[[dict], None]   # it gets each message of one reply. The last one is end, error or GONE


class _Reply:
    def __init__(self, hear: Hear):
        self.hear = hear
        self.stopped = False
        self.tools: set[str] = set()   # the calls that still run
        self.quiet_since = 0.0   # from here on, only the model or nothing runs. It counts after 停止


class PeasProcess:
    def __init__(self, command: list[str], cwd: Path, env: dict[str, str]):
        """Raises an OSError when the program cannot start."""
        self.command = command
        self._lock = threading.Lock()
        self._replies: dict[str, _Reply] = {}
        self._places: set[str] = set()   # the replies that chose this program and did not start yet. It waits for them
        self._early: list[bytes] | None = []   # the lines from before "ready". None: it is ready
        self._why: tuple[str, str | int | None] | None = None   # (why, code) when it stops or ended
        self._retired = False
        self._lines: queue.SimpleQueue[bytes | None] = queue.SimpleQueue()   # None: no more
        self._tree = process_tree.Running(command, cwd=cwd, env=env)
        for work in (self._listen, self._write):
            threading.Thread(target=work, daemon=True).start()
        _later(START_SECONDS, self._check_start)

    # --- for the client. Each call comes back at once

    @property
    def works(self) -> bool:
        return self._why is None

    def take_place(self, id: str) -> bool:
        """Keep a place for this reply: also a retired program waits for it, until reply() or free_place().
        False: it takes no new reply, because it ended, or because another program should take its place."""
        with self._lock:
            if self._why is not None or self._retired:
                return False
            self._places.add(id)
            return True

    def free_place(self, id: str) -> None:
        """This reply does not start."""
        with self._lock:
            self._places.discard(id)
            over = self._over()
        if over:
            self.stop(over)

    def reply(self, start: dict, hear: Hear) -> None:
        """start: the fields of "start". hear runs on another thread, or here when the program ended already."""
        line = protocol.encode("start", **start)
        with self._lock:
            gone = self._why
            if gone is None:
                self._places.discard(start["id"])
                self._replies[start["id"]] = _Reply(hear)
                self._send(line)
        if gone is not None:
            hear(_gone(gone))

    def stop_reply(self, id: str) -> None:
        """停止. The program says when the reply ended. When it does not, the whole program stops, but only after the other
        replies in it: until then it is retired, so that the new ones do not hold it."""
        with self._lock:
            reply = self._replies.get(id)
            if reply is None or reply.stopped:
                return
            reply.stopped, reply.quiet_since = True, time.monotonic()
            self._send(protocol.encode("stop", id=id))
        _later(STOP_SECONDS, lambda: self._check_stop(id))

    def retire(self) -> None:
        """Another program takes its place: it stops after its last reply."""
        with self._lock:
            self._retired = True
            over = self._over()
        if over:
            self.stop(over)

    def stop(self, why: str = CLOSED, code: str | int | None = None) -> None:
        """Stop the program and all that it started. Each open reply hears why."""
        with self._lock:
            self._why = self._why or (why, code)
        self._tree.stop()   # its stdout ends, and _listen does the rest

    # --- the threads

    def _send(self, line: bytes) -> None:
        if self._early is not None:
            self._early.append(line)
        else:
            self._lines.put(line)

    def _write(self) -> None:
        """A thread of its own: a program that does not read must not hold the caller."""
        try:
            while (line := self._lines.get()) is not None:
                self._tree.stdin.write(line)
                self._tree.stdin.flush()
        except OSError:   # it ended. _listen sees that too
            pass
        finally:
            try:
                self._tree.stdin.close()
            except OSError:
                pass

    def _listen(self) -> None:
        why, code = ENDED, None
        try:
            for line in self._tree.stdout:
                message = protocol.decode(line)
                if message["kind"] == "cannot_start":
                    why, code = NOT_STARTED, message["error_type"]
                    break
                if message["kind"] == "ready":
                    if message["protocol"] != protocol.VERSION:
                        why = OTHER_VERSION
                        break
                    self._is_ready()
                elif "id" in message:
                    self._heard(message)
        except (ValueError, OSError):   # a line that is not of the protocol: a mistake in the program
            pass
        finally:
            exit_code = self._tree.stop(EXIT_SECONDS)
            with self._lock:
                self._why = self._why or (why, exit_code if why == ENDED else code)
                replies, self._replies = list(self._replies.values()), {}
            self._lines.put(None)
            self._tree.stdout.close()
            for reply in replies:
                reply.hear(_gone(self._why))

    def _is_ready(self) -> None:
        with self._lock:
            early, self._early = self._early or [], None
            for line in early:
                self._lines.put(line)
            for reply in self._replies.values():
                reply.quiet_since = time.monotonic()

    def _heard(self, message: dict) -> None:
        is_last = message["kind"] in ("end", "error")
        with self._lock:
            reply = self._replies.pop(message["id"], None) if is_last else self._replies.get(message["id"])
            if reply is None:
                return
            if message["kind"] == "tool":
                if message["phase"] == "start":
                    reply.tools.add(message["call"])
                else:
                    reply.tools.discard(message["call"])
                    reply.quiet_since = time.monotonic()
            over = self._over()
        reply.hear(message)
        if over:
            self.stop(over)

    # --- the time limits

    def _check_start(self) -> None:
        if self._early is not None and self._why is None:
            self.stop(TOO_SLOW)

    def _check_stop(self, id: str) -> None:
        with self._lock:
            reply = self._replies.get(id)
            if reply is None or self._why is not None:
                return
            rest = self._rest(reply)
            if rest <= 0:
                self._retired = True   # the other replies go on, and no new one comes
            over = self._over()
        if over:
            self.stop(over)
        else:
            _later(rest if rest > 0 else STOP_SECONDS, lambda: self._check_stop(id))

    def _rest(self, reply: _Reply) -> float:
        """How many seconds a stopped reply still has. A tool that runs finishes, and the start has its own time limit."""
        return STOP_SECONDS if reply.tools or self._early is not None else reply.quiet_since + STOP_SECONDS - time.monotonic()

    def _over(self) -> str | None:
        """Why the program must stop now, or None. From then on, it is retired: a new reply would end with it."""
        if self._places:
            return None
        if self._replies:   # HANGS: each one that is left was stopped, and its time is up
            over = HANGS if all(reply.stopped and self._rest(reply) <= 0 for reply in self._replies.values()) else None
        else:
            over = CLOSED if self._retired else None
        self._retired = self._retired or over is not None
        return over


def _gone(why: tuple[str, str | int | None]) -> dict:
    return {"kind": GONE, "why": why[0], "code": why[1]}


def _later(seconds: float, work: Callable[[], None]) -> None:
    timer = threading.Timer(seconds, work)
    timer.daemon = True
    timer.start()
