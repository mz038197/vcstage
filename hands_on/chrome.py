"""A clean Chrome that only this program can control, and that does not outlive this program.

The DevTools connection is a pair of pipes that only this Chrome and this program have. It opens no port. Windows closes Chrome when this program ends, also when
somebody stops it by force, and a small second program then deletes the folder of browser data."""

from __future__ import annotations

import ctypes
import json
import msvcrt
import os
import queue
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import winreg
from contextlib import contextmanager
from ctypes import wintypes
from pathlib import Path
from typing import Iterator

FOLDER = Path(tempfile.gettempdir()) / "vcstage-hands-on-browser"   # one name, so the next start finds what a stop left
WAIT = 30.0   # seconds for an answer of Chrome. The first one also waits for its start
FLAGS = ["--no-first-run", "--no-default-browser-check", "--disable-background-mode", "--disable-sync",
         "--disable-extensions", "--no-startup-window", "--remote-debugging-pipe"]
# Chrome must not offer to save the password
PREFERENCES = {"credentials_enable_service": False, "profile": {"password_manager_enabled": False}}


class BrowserError(Exception):
    """The browser cannot be used. The text is for a person and never has words of a page, a password or a token."""


class Chrome:
    """The DevTools connection. All its tabs are in one private context, which Chrome keeps only in the memory."""

    def __init__(self, process: subprocess.Popen, send, receive):
        self.process, self._send, self._receive = process, send, receive
        self._number, self._answers = 0, queue.Queue()
        threading.Thread(target=self._read, daemon=True).start()
        self.context = self.call("Target.createBrowserContext", disposeOnDetach=True)["browserContextId"]

    def _read(self) -> None:
        data = b""
        try:
            while more := os.read(self._receive.fileno(), 65536):
                *messages, data = (data + more).split(b"\0")
                for message in messages:
                    self._answers.put(json.loads(message))
        except (OSError, ValueError):   # the pipe is closed
            pass
        self._answers.put(None)

    def call(self, method: str, session: str | None = None, **values) -> dict:
        """One DevTools call. An error does not repeat the values: one of them can be the token."""
        self._number += 1
        message = {"id": self._number, "method": method, "params": values, **({"sessionId": session} if session else {})}
        try:
            self._send.write(json.dumps(message).encode() + b"\0")
            while answer := self._answers.get(timeout=WAIT):
                if answer.get("id") == self._number:
                    if "error" in answer:
                        raise BrowserError(f"Chrome 不接受 {method}。")
                    return answer["result"]
        except (OSError, queue.Empty):
            pass
        raise BrowserError("Chrome 沒有回應，或視窗被關掉了。") from None

    def open(self, url: str) -> str:
        """Open a tab, and give the session for ask()."""
        tab = self.call("Target.createTarget", url=url, browserContextId=self.context)["targetId"]
        return self.call("Target.attachToTarget", targetId=tab, flatten=True)["sessionId"]

    def ask(self, session: str, script: str) -> bool:
        """What the script returns in this tab. False also while the page changes."""
        try:
            answer = self.call("Runtime.evaluate", session, expression=f"(async () => {{ {script} }})()",
                               awaitPromise=True, returnByValue=True)
        except BrowserError:
            return False
        return answer["result"].get("value") is True

    def wait(self) -> None:
        """Until the person closed the last tab. The connection can keep Chrome itself open after that."""
        while self.process.poll() is None:
            try:
                tabs = self.call("Target.getTargets")["targetInfos"]
            except BrowserError:
                return
            if not any(tab["type"] == "page" and tab.get("browserContextId") == self.context for tab in tabs):
                return
            time.sleep(0.5)


@contextmanager
def opened() -> Iterator[Chrome]:
    """Chrome with no tab. At the end it closes Chrome and deletes its data."""
    delete_data()
    (FOLDER / "Default").mkdir(parents=True)
    (FOLDER / "Default" / "Preferences").write_text(json.dumps(PREFERENCES), encoding="utf-8")
    with _deleted_after_a_stop():
        try:
            with _job() as job, _running(job) as chrome:
                yield chrome
        finally:
            delete_data()   # after the job: no program of this Chrome is left then


@contextmanager
def _running(job: int) -> Iterator[Chrome]:
    to_chrome, from_us = os.pipe()
    from_chrome, to_us = os.pipe()
    with open(from_us, "wb", buffering=0) as send, open(from_chrome, "rb", buffering=0) as receive:
        try:
            process = _start(to_chrome, to_us)
        finally:
            os.close(to_chrome)   # only Chrome has these ends now, so a closed Chrome ends the connection
            os.close(to_us)
        try:
            _check(_kernel.AssignProcessToJobObject(job, int(process._handle)))
            yield Chrome(process, send, receive)
        finally:
            process.kill()
            process.wait()


def _start(read: int, write: int) -> subprocess.Popen:
    handles = [msvcrt.get_osfhandle(read), msvcrt.get_osfhandle(write)]
    for handle in handles:
        os.set_handle_inheritable(handle, True)
    # only these two handles go to Chrome
    only = subprocess.STARTUPINFO(lpAttributeList={"handle_list": handles})
    return subprocess.Popen([chrome_path(), *FLAGS, f"--remote-debugging-io-pipes={handles[0]},{handles[1]}",
                             f"--user-data-dir={FOLDER}"], startupinfo=only)


def delete_data() -> None:
    """Delete the folder. Chrome keeps the file "lockfile" there while it runs, so an open browser stays as it is."""
    end = time.monotonic() + 10
    while FOLDER.exists():
        if not (FOLDER / "lockfile").exists():
            shutil.rmtree(FOLDER, ignore_errors=True)   # the last processes of Chrome can hold a file for a moment
        if time.monotonic() > end:
            raise BrowserError(f"瀏覽器資料還在：{FOLDER}。請先關掉測試用的 Chrome 視窗。")
        time.sleep(0.1)


def chrome_path() -> str:
    for root in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
        try:
            return winreg.QueryValue(root, r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\chrome.exe")
        except FileNotFoundError:
            pass
    raise BrowserError("這台電腦沒有 Chrome。")


# --- when this program is stopped by force

@contextmanager
def _deleted_after_a_stop() -> Iterator[None]:
    """A second program that deletes the folder when this one is gone. Its input ends then, whatever the reason."""
    words = [sys.executable, "-m", "hands_on.chrome", str(FOLDER)]
    read, write = os.pipe()
    try:
        # A program between the two starts it and ends. So a stop of this program and all its children does not reach it.
        # It has no window of its own and not the one of this program, so it goes on when that window closes.
        code = ("import subprocess, sys; "
                "subprocess.Popen(sys.argv[1:], stdin=sys.stdin, creationflags=subprocess.CREATE_NO_WINDOW)")
        subprocess.run([sys.executable, "-c", code, *words], stdin=read, stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL, cwd=Path(__file__).resolve().parent.parent, check=True)
        yield
    finally:
        os.close(read)
        os.close(write)


class _Limits(ctypes.Structure):   # JOBOBJECT_EXTENDED_LIMIT_INFORMATION, with the basic limits and the IO counters in it
    _fields_ = [("PerProcessUserTimeLimit", ctypes.c_int64), ("PerJobUserTimeLimit", ctypes.c_int64),
                ("LimitFlags", wintypes.DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t),
                ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", wintypes.DWORD),
                ("Affinity", ctypes.c_size_t), ("PriorityClass", wintypes.DWORD), ("SchedulingClass", wintypes.DWORD),
                ("IoInfo", ctypes.c_uint64 * 6), ("ProcessMemoryLimit", ctypes.c_size_t),
                ("JobMemoryLimit", ctypes.c_size_t), ("PeakProcessMemoryUsed", ctypes.c_size_t),
                ("PeakJobMemoryUsed", ctypes.c_size_t)]


EXTENDED_LIMITS, KILL_ON_JOB_CLOSE = 9, 0x2000
_kernel = ctypes.WinDLL("kernel32", use_last_error=True)
_kernel.CreateJobObjectW.argtypes, _kernel.CreateJobObjectW.restype = [ctypes.c_void_p, wintypes.LPCWSTR], wintypes.HANDLE
_kernel.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
_kernel.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
_kernel.CloseHandle.argtypes = [wintypes.HANDLE]


@contextmanager
def _job() -> Iterator[int]:
    """Windows ends every program in this job when the last handle of the job closes. Only this program has a handle."""
    job = _check(_kernel.CreateJobObjectW(None, None))
    try:
        limits = _Limits(LimitFlags=KILL_ON_JOB_CLOSE)
        _check(_kernel.SetInformationJobObject(job, EXTENDED_LIMITS, ctypes.byref(limits), ctypes.sizeof(limits)))
        yield job
    finally:
        _kernel.CloseHandle(job)


def _check(answer):
    if not answer:
        raise ctypes.WinError(ctypes.get_last_error())
    return answer


if __name__ == "__main__":   # the second program
    FOLDER = Path(sys.argv[1])
    sys.stdin.buffer.read()
    delete_data()
