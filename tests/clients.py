"""The browsers that the tests use. The real source address and Host matter (docs/adr/0007)."""

import socket
from contextlib import contextmanager

from fastapi.testclient import TestClient

from shell import server


def this_computer(**headers):
    """The browser of the computer that runs VCStage."""
    return TestClient(server.app, base_url="http://127.0.0.1:8790", client=("127.0.0.1", 50000), headers=headers)


def is_closed(port) -> bool:
    """Did VCStage close this port? A request to its number does not tell: the test of another process can have the number by now."""
    return port._socket.fileno() == -1 and not port._thread.is_alive()


@contextmanager
def nobody_answers():
    """An address with no server. It holds its port and does not listen, so no other test can get the port."""
    with socket.socket() as closed:
        closed.bind(("127.0.0.1", 0))
        yield f"http://127.0.0.1:{closed.getsockname()[1]}"


def another_computer():
    """The browser of a classmate on the same network, with uv run app --host 0.0.0.0."""
    return TestClient(server.app, base_url="http://192.168.1.20:8790", client=("192.168.1.35", 50000))
