"""shell/peas/peas_exec.py: the most time that one command of a PEAS agent gets (docs/adr/0014).
The commands are real ones. test_peas_real.py runs the same file with the real tool. It cannot wait for the maximum."""

import importlib.util
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

FILE = Path(__file__).resolve().parent.parent / "shell" / "peas" / "peas_exec.py"
NAP = 40   # seconds that the command would take


@pytest.fixture
def peas_exec():
    spec = importlib.util.spec_from_file_location("peas_exec", FILE)   # shell/peas/ is not in sys.path
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def run(peas_exec, tmp_path):
    """subprocess.run() as the tool exec gets and calls it."""
    tool = SimpleNamespace(decode_process_output=lambda data: data.decode("utf-8", "replace"))
    peas_exec.install(tool)
    return lambda command, timeout: tool.subprocess.run(command, timeout=timeout, capture_output=True, shell=True, cwd=tmp_path)


def nap(seconds):
    return f'"{sys.executable}" -c "import time; print(1, flush=True); time.sleep({seconds})"'


def test_the_maximum_is_ten_minutes(peas_exec):
    assert peas_exec.MOST_SECONDS == 10 * 60


def test_a_command_that_asks_for_more_stops_at_the_maximum(peas_exec, run, monkeypatch):
    monkeypatch.setattr(peas_exec, "MOST_SECONDS", 2)
    before = time.monotonic()
    with pytest.raises(RuntimeError) as stopped:
        run(nap(NAP), timeout=3600)
    assert time.monotonic() - before < NAP / 2
    said = str(stopped.value)
    assert "超過 2 秒" in said and "最多 2 秒" in said and "3600" not in said and said.endswith("1")


def test_a_command_that_asks_for_less_keeps_its_own_time(run):
    before = time.monotonic()
    with pytest.raises(RuntimeError) as stopped:
        run(nap(NAP), timeout=2)
    assert time.monotonic() - before < NAP / 2
    assert "超過 2 秒" in str(stopped.value) and "最多" not in str(stopped.value)


def test_a_command_that_ends_in_time_gives_its_output(run):
    done = run(nap(0), timeout=3600)
    assert isinstance(done, subprocess.CompletedProcess) and (done.returncode, done.stdout.split()) == (0, [b"1"])
