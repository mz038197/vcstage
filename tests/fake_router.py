"""The classroom router on a real local socket, for 朗讀, 語音輸入 and 決策 (docs/adr/0012). For 連結 it has the entries of
fake_router_oauth.py, and for 即時字幕, 即時通話 and 即時口譯 the WebSocket of fake_router_realtime.py with
fake_router_captions.py, fake_router_call.py and fake_router_translation.py.

It only keeps what VCStage sends and gives the answer that the test chose. The bodies of refusal() have the form of
vans_coding_router: make_openai_error_body in src/presentation/fastapi/openai_errors.py.

The models of the class session follow src/domain/classroom_model_choice.py and _assert_shelf_allowed in
src/application/use_cases/api_use_case.py there. An empty shelf closes the function (403), but its list is still a 200:
only vcr-auto for 自動, and an empty list for 學生自選.
"""

import json
import re
import socket
import threading
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from fake_router_call import INTENT as CALL
from fake_router_call import CallConnection
from fake_router_captions import INTENT as CAPTIONS
from fake_router_captions import CaptionsConnection
from fake_router_oauth import OAuth
from fake_router_realtime import PATH as REALTIME
from fake_router_realtime import Realtime
from fake_router_translation import PATH as TRANSLATIONS
from fake_router_translation import TranslationConnection

from shell import ai, ai_access, server

KEY = "fake-classroom-key-1"
ROUTER_TEXT = "router-own-words"   # the message of each refusal: no page may get it
GOOGLE_SPEECH = "openrouter@google/gemini-3.8-flash-tts"   # the model of 朗讀 (docs/adr/0012)
CLOSED = {"/v1/audio/speech": "tts_disabled", "/v1/audio/transcriptions": "speech_transcription_disabled",
          "/v1/decisions": "decision_disabled",
          "/v1/realtime/transcription": "realtime_transcription_disabled",
          "/v1/realtime": "voice_conversation_disabled",
          TRANSLATIONS: "realtime_translation_disabled"}   # path: the code when its shelf is empty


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
        self.lists_asked: list[Received] = []   # the questions for a list of models. They are not in received
        self.list_answer = None               # (status, body): a list that does not work
        self.dead_keys: set[str] = set()      # the router answers 401 to these
        self.early_keys: set[str] = set()     # the class session of these did not start yet
        self.picked = False                   # True: the teacher chose 學生自選. False: 自動
        self.shelves = {"/v1/audio/speech": ["openai@fake-speech", GOOGLE_SPEECH],
                        "/v1/audio/transcriptions": ["openai@fake-listen-1", "openai@fake-listen-2"],
                        "/v1/decisions": ["openrouter@fake/decide-1", "openrouter@fake/decide-2"],
                        "/v1/realtime/transcription": ["openai@fake-captions-1", "openai@fake-captions-2"],   # 即時字幕
                        TRANSLATIONS: ["openai@fake-translate-1", "openai@fake-translate-2"],   # 即時口譯
                        "/v1/realtime": ["openai@fake-call-1", "openai@fake-call-2"],   # 即時通話
                        "/v1": ["openai@fake-chat-1", "openrouter@fake/chat-2"]}   # the list of /v1/models: for a PEAS agent
        self.arrived = threading.Event()      # set when a request arrived
        self.may_answer = threading.Event()   # clear it to hold the answer
        self.may_answer.set()
        self.closed = threading.Event()       # set when VCStage closed the connection of a held request
        self.chat = None                      # the model of a PEAS agent: see stream(). None: answers() counts for it too
        self.realtime = Realtime(ROUTER_TEXT, {CAPTIONS: CaptionsConnection, CALL: CallConnection,
                                               TRANSLATIONS: TranslationConnection})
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

    @property
    def keys(self):
        return [request.headers["authorization"].removeprefix("Bearer ") for request in self.received]

    @property
    def models(self):
        return [model_in(request.body) for request in self.received]

    def refusal_of_key(self, headers):
        key = headers.get("authorization", "").removeprefix("Bearer ")
        if key in self.early_keys:
            return 403, refusal("api_key_not_started")
        if key in self.dead_keys or (key == self.oauth.key and not self.oauth.usable):
            return 401, refusal("api_key_expired")
        return None

    def refusal_of_model(self, path, body):
        if path not in CLOSED:
            return None
        if not self.shelves[path]:
            return 403, refusal(CLOSED[path])
        open_now = self.shelves[path] if self.picked else ["vcr-auto"]
        return None if model_in(body) in open_now else (403, refusal("model_not_allowed"))

    def refusal_of_live(self, function, key, model):
        """The code when the router refuses a connection of this function: see Realtime."""
        if function == CAPTIONS:
            return self.refusal_of_captions(key, model)
        if function == TRANSLATIONS:
            return self.refusal_on_shelf(TRANSLATIONS, "realtime_translation_not_supported", key, model)
        if function == CALL:
            return self.refusal_on_shelf("/v1/realtime", "voice_conversation_not_supported", key, model)
        return "invalid_intent"   # no function of VCStage asks for this

    def refusal_of_captions(self, key, model):
        return self.refusal_on_shelf("/v1/realtime/transcription", "realtime_transcription_not_supported", key, model)

    def refusal_on_shelf(self, path, no_model, key, model):
        """The code, as in open_realtime of api_use_case.py there. A WebSocket does not say what is wrong with the key.
        no_model: the code when no model on this shelf can do it."""
        if self.refusal_of_key({"authorization": f"Bearer {key}"}):
            return "invalid_api_key"
        refused = self.refusal_of_model(path, json.dumps({"model": model}))
        if refused:
            return refused[1]["error"]["code"]
        usable = [name for name in ([model] if self.picked else self.shelves[path]) if name.startswith("openai@")]
        return None if usable else no_model

    def list_of_models(self, path, headers):
        """(status, JSON) for GET <path of a function>/models, or None."""
        shelf = path.removesuffix("/models")
        if shelf == path or shelf not in self.shelves:
            return None
        self.lists_asked.append(Received(path, headers, b""))
        self.may_answer.wait()
        ids = self.shelves[shelf] if self.picked else ["vcr-auto"]
        return self.refusal_of_key(headers) or self.list_answer or (
            200, {"object": "list", "data": [{"id": name, "object": "model"} for name in ids]})

    def stream(self, handler, body):
        """The stream of a chat model, as POST /v1/responses gives it: PEAS uses the Responses API. chat(body) gives the parts of
        the answer: a text, (tool, arguments), or None. After None, the model says nothing more until VCStage closes the
        connection."""
        def send(kind, **fields):
            handler.wfile.write(f"event: {kind}\ndata: {json.dumps({'type': kind, 'sequence_number': 0, **fields})}\n\n".encode())

        def item(status, **fields):
            return {"id": f"item_{len(done)}", "status": status, **fields}

        def message(status, *texts):
            content = [{"type": "output_text", "text": text, "annotations": []} for text in texts]
            return item(status, type="message", role="assistant", content=content)

        def end_message():
            if said:
                complete = message("completed", "".join(said))
                send("response.output_item.done", output_index=len(done), item=complete)
                done.append(complete)
                said.clear()

        response = {"id": "resp", "object": "response", "created_at": 0, "model": body["model"], "parallel_tool_calls": True,
                    "tool_choice": "auto", "tools": []}
        done, said = [], []   # the complete items of the answer, and the parts of the open text
        handler.send_response(200)
        handler.send_header("Content-Type", "text/event-stream")
        handler.end_headers()
        send("response.created", response={**response, "status": "in_progress", "output": []})
        for part in self.chat(body):
            if part is None:
                handler.connection.settimeout(60)
                try:
                    gone = handler.connection.recv(1) == b""
                except TimeoutError:
                    gone = False
                except OSError:
                    gone = True
                if gone:
                    self.closed.set()
                return
            if isinstance(part, str):
                if not said:
                    send("response.output_item.added", output_index=len(done), item=message("in_progress"))
                said.append(part)
                send("response.output_text.delta", output_index=len(done), item_id=f"item_{len(done)}", content_index=0,
                     delta=part, logprobs=[])
            else:
                end_message()
                name, args = part
                call = {"type": "function_call", "call_id": f"call_{len(body['input'])}_{len(done)}", "name": name}
                send("response.output_item.added", output_index=len(done), item=item("in_progress", **call, arguments=""))
                send("response.function_call_arguments.delta", output_index=len(done), item_id=f"item_{len(done)}",
                     delta=json.dumps(args))
                complete = item("completed", **call, arguments=json.dumps(args))
                send("response.output_item.done", output_index=len(done), item=complete)
                done.append(complete)
        end_message()
        usage = {"input_tokens": 1, "output_tokens": 1, "total_tokens": 2, "input_tokens_details": {"cached_tokens": 0},
                 "output_tokens_details": {"reasoning_tokens": 0}}
        send("response.completed", response={**response, "status": "completed", "output": done, "usage": usage})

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
        self.realtime.stop()
        self._server.shutdown()
        self._server.server_close()

    def _handler(router):
        class Handler(BaseHTTPRequestHandler):
            def handle(self):
                start = self.connection.recv(len(TRANSLATIONS) + 5, socket.MSG_PEEK).decode("latin-1")
                if any(start.startswith((f"GET {path}?", f"GET {path} ")) for path in (REALTIME, TRANSLATIONS)):
                    router.realtime.serve(self.connection, router.refusal_of_live)
                else:
                    super().handle()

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
                given = (router.oauth.post(self.path, headers, body) or router.refusal_of_key(headers)
                         or router.refusal_of_model(self.path, body))
                if given:
                    router.answers_now(self, given)
                    return
                if router.chat and self.path == "/v1/responses":
                    router.stream(self, json.loads(body))
                    return
                status, headers, content = router._answer
                self.send_response(status)
                for name, value in {**headers, "Content-Length": str(len(content))}.items():
                    self.send_header(name, value)
                self.end_headers()
                self.wfile.write(content)

            def do_GET(self):   # the check of a key, or a list of models. In all other cases only a followed redirect gives a GET
                headers = {name.lower(): value for name, value in self.headers.items()}
                given = router.oauth.get(self.path, self.headers) or router.list_of_models(self.path, headers)
                if given:
                    router.answers_now(self, given)
                    return
                router.received.append(Received(self.path, dict(self.headers), b""))
                self.send_response(204)
                self.end_headers()

            def log_message(self, *_args):
                pass

        return Handler


def model_in(body):
    """The model of a JSON body, or of the form of 語音輸入."""
    try:
        return json.loads(body)["model"]
    except (ValueError, KeyError, TypeError):
        found = re.search(rb'name="model"\r\n\r\n([^\r]*)', body)
        return found and found[1].decode()


def refusal(code=None):
    return {"error": {"message": ROUTER_TEXT, "type": "server_error", "param": None, "code": code}}


def write_key(key=KEY):
    server.ENV_FILE.write_text(f"MITAC_EMAIL=student@example.com\nVCR_API_KEY={key}\n", encoding="utf-8")


@pytest.fixture
def router(tmp_path, monkeypatch):
    """VCStage calls this router, and the .env of the project is a temporary file with KEY."""
    fake = FakeRouter()
    monkeypatch.setattr(ai, "ROUTER", fake.url)
    monkeypatch.setattr(ai_access, "PICKED", {})   # what VCStage learned from another fake router
    monkeypatch.setattr(server, "ENV_FILE", tmp_path / ".env")
    monkeypatch.setattr(server, "MOCK", False)
    write_key()
    yield fake
    fake.stop()
