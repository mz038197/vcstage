"""One process runs many tests, and VCStage keeps its state in shell.server.STATE. So a test could see what an earlier one
left there, such as an agent window that is closed now. conftest.py uses this for each test."""

import sys
from contextlib import contextmanager

NOT_RESTORED = "messages"   # each reply takes itself out at its end, also after the test. So an old number would be wrong


@contextmanager
def state_goes_back():
    """After the block, STATE has the same values as before it. What is open stays open: the test closes it."""
    before = values()
    try:
        yield
    finally:
        now = values()
        for name in now.keys() - before.keys():
            delattr(sys.modules["shell.server"].STATE, name)   # the value of the class counts again
        for name, value in before.items():
            setattr(sys.modules["shell.server"].STATE, name, value)


def values() -> dict:
    server = sys.modules.get("shell.server")   # a test that does not use VCStage does not wait for its import
    return {name: value for name, value in vars(server.STATE).items() if name != NOT_RESTORED} if server else {}
