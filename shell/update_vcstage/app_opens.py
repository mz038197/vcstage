"""Does `uv run app` open? The publish tool (publish/template.py) and 更新 VCStage both ask here."""

from __future__ import annotations

import os
import signal
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

if __package__:   # publish/template.py
    from .uv_settings import without_other_work
else:             # the update program
    from uv_settings import without_other_work

START_SECONDS = 180   # the first `uv run app` also downloads the packages


def stop(process: subprocess.Popen) -> None:
    """Stop uv and the app that it started."""
    if os.name == "nt":
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(process.pid)], capture_output=True)
    else:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    process.wait()


def student_environment() -> dict[str, str]:
    """Without the .venv that runs this program: its `app` would open in place of the one in the folder."""
    env = without_other_work()
    if sys.prefix != sys.base_prefix:   # not for a Python of the computer: uv can be next to it
        ours = Path(sys.prefix).resolve()
        env["PATH"] = os.pathsep.join(place for place in os.environ.get("PATH", "").split(os.pathsep)
                                      if place and ours not in Path(place).resolve().parents)
    return env


def why_it_does_not_open(folder: Path, seconds: float = START_SECONDS) -> str | None:
    """Start `uv run app` as a student does, and open the first page. None: it opens.

    The app writes in this folder: it applies new Migrations, and uv makes .venv. So never give it the project itself."""
    with socket.create_server(("127.0.0.1", 0)) as free:
        port = free.getsockname()[1]
    browser = urllib.request.build_opener(urllib.request.ProxyHandler({}))   # a proxy cannot reach this computer
    with tempfile.TemporaryFile() as output:
        process = subprocess.Popen(["uv", "run", "app", "--no-browser", "--port", str(port)], cwd=folder,
                                   env={**student_environment(), "PYTHONIOENCODING": "utf-8"}, stdin=subprocess.DEVNULL,
                                   stdout=output, stderr=subprocess.STDOUT, start_new_session=True)
        try:
            end = time.monotonic() + seconds
            while process.poll() is None and time.monotonic() < end:
                try:
                    with browser.open(f"http://127.0.0.1:{port}/", timeout=5) as page:
                        if page.status == 200:
                            return None
                except OSError:
                    time.sleep(0.3)
        finally:
            stop(process)
        output.seek(0)
        return f"uv run app 打不開：\n{output.read().decode('utf-8', 'replace')[-2000:]}"
