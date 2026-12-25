"""A second VCStage on the same project folder, in a process of its own (test_peas_two_programs.py):
second_vcstage.py <project folder> <control folder of fake_peas.py> <address of the fake router> <port>"""

import os
import sys
from pathlib import Path

TESTS = Path(__file__).resolve().parent
sys.path[:0] = [str(TESTS.parent), str(TESTS)]

import uvicorn  # noqa: E402

from shell import ai, peas_client, peas_install, server  # noqa: E402

root, control, router, port = Path(sys.argv[1]), sys.argv[2], sys.argv[3], int(sys.argv[4])
os.environ["FAKE_PEAS"] = control
server.ROOT, server.ENV_FILE, server.AGENTS_FILE, server.MOCK = root, root / ".env", root / "agents.json", False
ai.ROUTER = router
peas_install.python = lambda _root: (Path(sys.executable), None)
peas_client.PROGRAM = TESTS / "fake_peas.py"
uvicorn.run(server.app, port=port, log_level="warning", timeout_graceful_shutdown=1)
