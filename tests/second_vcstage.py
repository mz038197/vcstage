"""A second VCStage on the same project folder, in a process of its own (test_peas_two_programs.py):
second_vcstage.py <project folder> <control folder of fake_peas.py> <address of the fake router>
Its first line of output is its port and its process number."""

import os
import socket
import sys
from pathlib import Path

TESTS = Path(__file__).resolve().parent
sys.path[:0] = [str(TESTS.parent), str(TESTS)]

import uvicorn  # noqa: E402

from shell import ai, peas_client, peas_install, server  # noqa: E402

root, control, router = Path(sys.argv[1]), sys.argv[2], sys.argv[3]
os.environ["FAKE_PEAS"] = control
server.ROOT, server.ENV_FILE, server.AGENTS_FILE, server.MOCK = root, root / ".env", root / "agents.json", False
ai.ROUTER = router
peas_install.python = lambda _root: (Path(sys.executable), None)
peas_client.PROGRAM = TESTS / "fake_peas.py"
listener = socket.create_server(("127.0.0.1", 0))
print(listener.getsockname()[1], os.getpid(), flush=True)
uvicorn.Server(uvicorn.Config(server.app, log_level="warning", timeout_graceful_shutdown=1)).run(sockets=[listener])
