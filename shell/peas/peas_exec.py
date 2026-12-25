"""The time limit of the tool exec: it also stops what the command started.

exec_tools.py of peas-agent-tools runs a command with subprocess.run(). On Windows, that ends only the shell when the time is up,
and then it waits for each other process that holds the output, such as a dev server. So the tool gets another run() here.
The model can ask for any time, so this file also has a maximum. All its other rules stay its own: the blocked words, the
folder, the environment, and what the agent reads of a command that ended.
Look at that file after an update of peas-agent-tools.
"""

from __future__ import annotations

import importlib.util
import subprocess
from pathlib import Path
from types import ModuleType, SimpleNamespace

MOST_SECONDS = 10 * 60   # for one command. The chat waits for it, and "停止" does not end it
MOST_LETTERS = 4000   # of the output of a command that was stopped, as the tool has it for the other ones


def install(exec_tools: ModuleType) -> None:
    """exec_tools: the module peas_agent_tools.exec_tools. It needs only run() of subprocess."""
    tree = _process_tree()

    def run(command: str, *, timeout: float, capture_output: bool, creationflags: int = 0, **options) -> subprocess.CompletedProcess:
        """capture_output and creationflags: process_tree.capture() always does what the tool asks for with them."""
        seconds = min(timeout, MOST_SECONDS)
        try:
            return tree.capture(command, seconds=seconds, **options)
        except subprocess.TimeoutExpired as over:
            said = "".join(exec_tools.decode_process_output(part or b"") for part in (over.output, over.stderr)).strip()
        # The tool writes "Error: " before it
        raise RuntimeError(f"這個指令超過 {seconds} 秒還沒有結束，所以停掉了它和它打開的程式。"
                           + (f"一個指令最多 {MOST_SECONDS} 秒。" if timeout > MOST_SECONDS else "")
                           + (f"停掉以前的輸出：\n{said[:MOST_LETTERS]}" if said else "停掉以前沒有輸出。"))

    exec_tools.subprocess = SimpleNamespace(run=run)


def _process_tree() -> ModuleType:
    """shell/process_tree.py. The folder shell/ is not in sys.path, so that none of its files hides a package."""
    spec = importlib.util.spec_from_file_location("process_tree", Path(__file__).resolve().parent.parent / "process_tree.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module
