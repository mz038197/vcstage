"""The classroom router on a real local socket, for 朗讀, 語音輸入 and 決策 (docs/adr/0012). For 連結 it has the entries of
fake_router_oauth.py.

It only keeps what VCStage sends and gives the answer that the test chose. The bodies of refusal() have the form of
vans_coding_router: make_openai_error_body in src/presentation/fastapi/openai_errors.py.
"""

import json
import threading
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from fake_router_oauth import OAuth

from shell import ai, server

KEY = "fake-classroom-key-1"
ROUTER_TEXT = "router-own-words"   # the message of each refusal: no page may get it


@dataclass(frozen=True)
class Received:
    path: str
    headers: dict[str, str]   # the names in small letters
    body: bytes

    @property
    def json(self):
        return json.loads(self.body)


class FakeRouter:
    def __init__(self):
        self.received: list[Received] = []
        self.arrived = threading.Event()      # set when a request arrived
        self.may_answer = threading.Event()   # clear it to hold the answer
        self.may_answer.set()
        self.closed = threading.Event()       # set when VCStage closed the connection of a held request
        self.answers()
        self._server = ThreadingHTTPServer(("127.0.0.1", 0), self._handler())
        self._server.daemon_threads = True
        self.url = f"http://127.0.0.1:{self._server.server_address[1]}/v1"
        self.oauth = OAuth(self.url.removesuffix("/v1"))
        threading.Thread(target=self._server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()

    def answers(self, body=b"", status=200, content_type="application/json", **headers):
        """Choose the answer of the next requests. A body that is not bytes goes out as JSON."""
        content = body if isinstance(body, bytes) else json.dumps(body).encode()
        self._answer = status, {"Content-Type": content_type, **headers}, content

    def refuses(self, status, code=None):
        self.answers(refusal(code), status)

    @staticmethod
    def answers_now(handler, given):
        status, data = given
        content = json.dumps(data).encode()
        handler.send_response(status)
        for name, value in (("Content-Type", "application/json"), ("Content-Length", str(len(content)))):
            handler.send_header(name, value)
        handler.end_headers()
        handler.wfile.write(content)

    def stop(self):
        self.may_answer.set()
        self._server.shutdown()
        self._server.server_close()

    def _handler(router):
        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
                headers = {name.lower(): value for name, value in self.headers.items()}
                router.received.append(Received(self.path, headers, body))
                router.arrived.set()
                self.connection.settimeout(0.05)
                while not router.may_answer.is_set():
                    try:
                        gone = self.connection.recv(1) == b""
                    except TimeoutError:
                        continue
                    except OSError:
                        gone = True
                    if gone:
                        router.closed.set()
                        self.close_connection = True
                        return
                self.connection.settimeout(5)
                given = router.oauth.post(self.path, headers, body)
                if given:
                    router.answers_now(self, given)
                    return
                status, headers, content = router._answer
                self.send_response(status)
                for name, value in {**headers, "Content-Length": str(len(content))}.items():
                    self.send_header(name, value)
                self.end_headers()
                self.wfile.write(content)

            def do_GET(self):   # the check of a key. In all other cases only a followed redirect gives a GET
                given = router.oauth.get(self.path, self.headers)
                if given:
                    router.answers_now(self, given)
                    return
                router.received.append(Received(self.path, dict(self.headers), b""))
                self.send_response(204)
                self.end_headers()

            def log_message(self, *_args):
                pass

        return Handler


def refusal(code=None):
    return {"error": {"message": ROUTER_TEXT, "type": "server_error", "param": None, "code": code}}


def write_key(key=KEY):
    server.ENV_FILE.write_text(f"MITAC_EMAIL=student@example.com\nVCR_API_KEY={key}\n", encoding="utf-8")


@pytest.fixture
def router(tmp_path, monkeypatch):
    """VCStage calls this router, and the .env of the project is a temporary file with KEY."""
    fake = FakeRouter()
    monkeypatch.setattr(ai, "ROUTER", fake.url)
    monkeypatch.setattr(server, "ENV_FILE", tmp_path / ".env")
    monkeypatch.setattr(server, "MOCK", False)
    write_key()
    yield fake
    fake.stop()
