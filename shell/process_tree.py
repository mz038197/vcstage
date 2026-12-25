"""Run a command in a new process, and stop it with every process that it started: run() and capture() when the time is up,
and Running.stop() when the caller wants it.

The PEAS program also uses this file, with its own Python (shell/peas/peas_exec.py): only the standard library is here."""

from __future__ import annotations

import os
import signal
import subprocess
import threading
from pathlib import Path
from typing import IO

REST_SECONDS = 5   # for the rest of the output of a command that was stopped


def run(command: list[str], *, seconds: float, cwd: Path, env: dict[str, str], output: IO | None = None) -> int:
    """The exit code. Raises subprocess.TimeoutExpired after it stopped the process and its child processes.

    The process gets no input: the stdio command of 我的工具 needs it for MCP, and the output too.
    output: a file for all that the process says. Without it, the output goes nowhere.
    """
    place = subprocess.DEVNULL if output is None else output
    options = dict(cwd=cwd, env=env, stdin=subprocess.DEVNULL, stdout=place, stderr=place)
    return (_run_windows if os.name == "nt" else _run_posix)(command, seconds, options)


def capture(command: str, *, seconds: float, **options) -> subprocess.CompletedProcess:
    """subprocess.run(command, capture_output=True, timeout=seconds, **options), but a TimeoutExpired comes only after all that
    the command started is stopped. What it left behind in time stays open, and ends at the latest with this process."""
    options |= dict(stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    return (_capture_windows if os.name == "nt" else _capture_posix)(command, seconds, options)


class Running:
    """A process that stays, with its stdin and stdout. Its other output goes nowhere. An OSError when it cannot start.

    On Windows, it also ends when this process ends in any way (_Job). On other systems it must end by itself when its
    stdin ends."""

    def __init__(self, command: list[str], *, cwd: Path, env: dict[str, str]):
        self._lock = threading.Lock()
        self._code: int | None = None
        options = dict(cwd=cwd, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        if os.name != "nt":
            self._process = subprocess.Popen(command, start_new_session=True, **options)
        else:
            self._job = _Job()
            try:
                self._process = _start_in_job(self._job, command, options)
            except BaseException:
                self._job.close()
                raise
        self.stdin, self.stdout = self._process.stdin, self._process.stdout

    def stop(self, wait: float = 0) -> int:
        """Stop it and all that it started, and give its exit code. Any thread can call it, also a second time.
        wait: seconds for a process that ends by itself now, so that the code is its own one."""
        with self._lock:
            if self._code is None:
                if os.name != "nt":   # an exit that began keeps its code. Before wait(): then the number still belongs to it
                    try:
                        os.killpg(self._process.pid, signal.SIGKILL)
                    except (ProcessLookupError, PermissionError):   # macOS: it ended, and nobody asked for its code yet
                        pass
                else:
                    try:
                        self._process.wait(wait)
                    except subprocess.TimeoutExpired:
                        pass
                    self._job.close()
                self._code = self._process.wait()
            return self._code


def _run_posix(command: list[str], seconds: float, options: dict) -> int:
    process = subprocess.Popen(command, start_new_session=True, **options)   # a session is also a process group
    try:
        return process.wait(seconds)
    except BaseException:
        os.killpg(process.pid, signal.SIGKILL)
        process.wait()
        raise


def _capture_posix(command: str, seconds: float, options: dict) -> subprocess.CompletedProcess:
    """The command gets a process group of its own, in the session of this process. A guard is in the group first: the group
    of this process ends with it, but this one would not."""
    guard = _guard()
    group = guard.pid
    try:
        process = subprocess.Popen(command, process_group=group, **options)
        try:
            output, error = process.communicate(timeout=seconds)
        except subprocess.TimeoutExpired:
            pass
        else:
            guard.kill()
            guard.wait()
            try:
                os.killpg(group, 0)   # is somebody left?
                _guards.append(_guard(group))
            except OSError:
                pass
            return subprocess.CompletedProcess(command, process.returncode, output, error)
    except BaseException:
        os.killpg(group, signal.SIGKILL)
        guard.wait()
        raise
    os.killpg(group, signal.SIGKILL)
    guard.wait()
    raise _too_long(process, seconds)


_guards: list[subprocess.Popen] = []   # of what the commands left behind. Without the object, its stdin would close


def _guard(group: int = 0) -> subprocess.Popen:
    """A process that stops its group when this process ends in any way: then its stdin ends. 0: a new group."""
    return subprocess.Popen(["/bin/sh", "-c", "read -r _; kill -9 0"], process_group=group, stdin=subprocess.PIPE,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def _too_long(process: subprocess.Popen, seconds: float) -> subprocess.TimeoutExpired:
    """After the stop: the error with the output until then."""
    try:
        output, error = process.communicate(timeout=REST_SECONDS)
    except subprocess.TimeoutExpired:   # a process that left the group holds it
        output = error = None
    return subprocess.TimeoutExpired(process.args, seconds, output, error)


def _run_windows(command: list[str], seconds: float, options: dict) -> int:
    """A job object holds the process and all that it starts, also after the process between them ended."""
    job = _Job()
    try:
        process = _start_in_job(job, command, options)
        code = process.wait(seconds)
        job.keep_processes()   # a program that the tool opened for the student stays open
        return code
    finally:
        job.close()


def _capture_windows(command: str, seconds: float, options: dict) -> subprocess.CompletedProcess:
    """As _run_windows. The job is in the job of this process, if it has one, so what stays open still ends with that one."""
    job = _Job()
    try:
        process = _start_in_job(job, command, options)
        output, error = process.communicate(timeout=seconds)
        job.keep_processes()
        return subprocess.CompletedProcess(command, process.returncode, output, error)
    except subprocess.TimeoutExpired:
        pass
    finally:
        job.close()
    raise _too_long(process, seconds)


def _start_in_job(job: _Job, command: list[str] | str, options: dict) -> subprocess.Popen:
    """The process starts suspended, so it cannot start another one before it is in the job.
    (The python.exe of a .venv is a launcher: it starts the real Python at once.)"""
    process = subprocess.Popen(command, creationflags=_CREATE_SUSPENDED | subprocess.CREATE_NO_WINDOW, **options)
    try:
        job.add(process)
    except BaseException:
        process.kill()   # it is not in the job
        raise
    return process


if os.name == "nt":
    import ctypes
    from ctypes import wintypes

    _CREATE_SUSPENDED = 0x4
    _EXTENDED_LIMITS = 9   # JobObjectExtendedLimitInformation
    _KILL_ON_JOB_CLOSE = 0x2000

    class _Limits(ctypes.Structure):
        """JOBOBJECT_EXTENDED_LIMIT_INFORMATION"""

        _fields_ = [("process_time", ctypes.c_int64), ("job_time", ctypes.c_int64), ("flags", wintypes.DWORD),
                    ("min_working_set", ctypes.c_size_t), ("max_working_set", ctypes.c_size_t),
                    ("active_processes", wintypes.DWORD), ("affinity", ctypes.c_size_t),
                    ("priority", wintypes.DWORD), ("scheduling", wintypes.DWORD),
                    ("io_counters", ctypes.c_uint64 * 6), ("memory", ctypes.c_size_t * 4)]

    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _kernel32.CreateJobObjectW.restype = wintypes.HANDLE
    _kernel32.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
    _kernel32.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    _kernel32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    _kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    _resume = ctypes.WinDLL("ntdll").NtResumeProcess   # Popen does not give the thread that ResumeThread needs
    _resume.argtypes = [wintypes.HANDLE]

    class _Job:
        """A Windows job object. close() stops its processes, and so does the end of this process, also a crash."""

        def __init__(self):
            self._handle = _kernel32.CreateJobObjectW(None, None)
            _check(self._handle)
            try:
                self._limit(_KILL_ON_JOB_CLOSE)
            except BaseException:
                self.close()
                raise

        def add(self, process: subprocess.Popen) -> None:
            """Put a suspended process in the job, and let it run."""
            handle = int(process._handle)
            _check(_kernel32.AssignProcessToJobObject(self._handle, handle))
            if _resume(handle) != 0:
                raise OSError("NtResumeProcess failed")

        def keep_processes(self) -> None:
            self._limit(0)

        def close(self) -> None:
            _kernel32.CloseHandle(self._handle)

        def _limit(self, flags: int) -> None:
            limits = _Limits(flags=flags)
            _check(_kernel32.SetInformationJobObject(
                self._handle, _EXTENDED_LIMITS, ctypes.byref(limits), ctypes.sizeof(limits)))

    def _check(result) -> None:
        if not result:
            raise ctypes.WinError(ctypes.get_last_error())
