"""Run a command in a new process, and stop it with every process that it started when the time is up."""

from __future__ import annotations

import os
import signal
import subprocess
from pathlib import Path
from typing import IO


def run(command: list[str], *, seconds: float, cwd: Path, env: dict[str, str], output: IO | None = None) -> int:
    """The exit code. Raises subprocess.TimeoutExpired after it stopped the process and its child processes.

    The process gets no input: the stdio command of 我的工具 needs it for MCP, and the output too.
    output: a file for all that the process says. Without it, the output goes nowhere.
    """
    place = subprocess.DEVNULL if output is None else output
    options = dict(cwd=cwd, env=env, stdin=subprocess.DEVNULL, stdout=place, stderr=place)
    return (_run_windows if os.name == "nt" else _run_posix)(command, seconds, options)


def _run_posix(command: list[str], seconds: float, options: dict) -> int:
    process = subprocess.Popen(command, start_new_session=True, **options)   # a session is also a process group
    try:
        return process.wait(seconds)
    except BaseException:
        os.killpg(process.pid, signal.SIGKILL)
        process.wait()
        raise


def _run_windows(command: list[str], seconds: float, options: dict) -> int:
    """A job object holds the process and all that it starts, also after the process between them ended.

    The process starts suspended, so it cannot start another one before it is in the job.
    (The python.exe of a .venv is a launcher: it starts the real Python at once.)
    """
    job = _Job()
    try:
        process = subprocess.Popen(command, creationflags=_CREATE_SUSPENDED | subprocess.CREATE_NO_WINDOW, **options)
        try:
            job.add(process)
            code = process.wait(seconds)
        except BaseException:
            process.kill()   # for the case that it is not in the job
            raise
        job.keep_processes()   # a program that the tool opened for the student stays open
        return code
    finally:
        job.close()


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
