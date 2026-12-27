"""A platform on a real local socket, for the tests that close a connection (docs/design/page-question.md, 3.2).

A fake client cannot show that a connection really closes, so here the real MitacClient talks to it over HTTP.
It also keeps agents and Apps, as the platform documents say (Ch.10, 11, 12 and 17).
"""

import base64
import json
import socket
import re
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlsplit

from shell import mitac

SILENT = "silent"       # the agent thinks: the platform sends not even a header
HALF = "half"           # the platform sends the first text, and then nothing
COMPLETE = "complete"   # the platform sends the whole answer
PROVIDER_KEY = "room-7b-only-teacher"   # the key of each provider. No rule of platform_errors.py knows it by its form
PROVIDER_URL = "http://models.school.example:11434/v1"


def provider(name, models):
    return {"name": name, "type": "hosted_vllm", "space_id": 2, "base_url": PROVIDER_URL, "api_key": PROVIDER_KEY,
            "available_models": models}


def message_event(parts: list[dict]) -> dict:
    """The event of a message of the student, as the platform gave it on 2026-12-27 (VC-674): a text before each image,
    names in camelCase, and the base64 for addresses."""
    kept, message = [], f"e-{uuid.uuid4()}"
    for number, part in enumerate(parts):
        if "inline_data" in part:
            image = part["inline_data"]
            data = base64.urlsafe_b64encode(base64.b64decode(image["data"])).decode().rstrip("=")
            kept += [{"text": f'[Uploaded Artifact: "artifact_{message}_{number}"]'},
                     {"inlineData": {"mimeType": image["mime_type"], "data": data}}]
        else:
            kept.append(part)
    return {"author": "user", "invocationId": message, "content": {"role": "user", "parts": kept}}


def image_names(event: dict) -> list[str]:
    """The names of the images in an event of message_event()."""
    return [part["text"].split('"')[1] for part in event["content"]["parts"][1:] if "text" in part]


class FakePlatform:
    def __init__(self):
        self.reply = COMPLETE
        self.events = [{"author": "a", "partial": True, "content": {"parts": [{"text": "配司康"}]}}]   # the answer
        self.on_question = lambda: None          # runs when a question arrives, before its answer
        self.reply_after = 0.0                   # seconds before the platform answers the question
        self.may_create = threading.Event()      # clear it to hold the answer of the create call
        self.may_create.set()
        self.creating = threading.Event()        # set when a create call arrives
        self.app_gone = False                    # True: the App of the question is deleted
        self.login_gone = False                  # True: the token of the student is too old
        self.may_list = threading.Event()        # clear it to hold the App list
        self.may_list.set()
        self.listing = threading.Event()         # set when a call for the App list arrives
        self.asked = threading.Event()           # set when a question arrived, and its first text left
        self.closed = threading.Event()          # set when VCStage closes the connection of a question
        self.deleted = threading.Event()         # set when a delete call arrives
        self.calls: list[str] = []
        self.sessions: set[str] = set()
        self.created: list[str] = []             # the id of each Session, also after its delete
        self.questions: list[str] = []           # the text of each question
        self.messages: list[dict] = []           # the new_message of each question, as it arrived
        self.histories: dict[str, list[dict]] = {}   # the id of a Session: its events. A question adds the message of the student
        self.refuses_image = lambda image: False   # a rule for {"mimeType", "data"}: the model refuses each message of a Session with such an image
        self.refusal = {"error": "litellm.BadRequestError: the words of the model", "error_type": "BadRequestError"}
        self.refusal_status = 200                # the documents say 503, when the error is the first thing that the platform sends
        self.rewinds: list[str | None] = []      # the rewind_before_invocation_id of each question
        self.can_rewind = True                   # False: the platform gets the rewind, but the old message stays
        self.artifacts: dict[str, list[str]] = {}   # the id of a Session: the names of its files. They stay after its delete
        # Agents and Apps. The numbers start at 101, so no App is the App 81 of the list below.
        self.space = {"id": 2, "name": "Space", "default_llm_provider_id": 5, "default_llm_model_name": "model"}
        self.agents: dict[int, dict] = {}
        self.apps: dict[int, dict] = {81: {"id": 81, "name": "quiz_teacher"}}
        self.providers: dict[int, dict] = {5: provider("學校的模型", ["model", "model-mini"]), 6: provider("教室的模型", ["qwen", "gemma"])}
        self.mcp_servers: list[dict] = []
        self.mcp_tools: dict[int, list] = {}     # the id of an MCP server: its tools, each a name or a dict
        self.chats: dict[int, list[dict]] = {}   # the id of an App: the Sessions that its list has
        self._last_number = 100                  # the platform never gives the number of a deleted one again
        self._doing = threading.Lock()           # two calls at the same moment must not get the same number
        self.agents_total: int | None = None     # the number of agents that the list says, when it says one
        self.reads: list[str] = []               # the path and the query of each GET for agents, Apps and the Space
        self.sent: list[tuple[str, str, dict]] = []      # (method, path, body) of each POST, PUT and DELETE for agents and Apps
        # What fails: "create" (a Session), "run", "sessions", or (method, end of the path): (status, body).
        self.failures: dict = {}
        self.retry_after: str | None = None
        self.lose_answer: tuple[str, str] | None = None  # (method, end of the path): it is done, but no answer leaves
        self.lose_request: tuple[str, str] | None = None   # the same, but the platform did not get the call
        self.connected_mcps: set[int] = set()    # the MCP servers that this account has authorized
        self.refuse = lambda method, path, body: None   # a rule of the test: it gives (status, body), or None to go on
        self.store = lambda item: item           # what the platform keeps of a new agent or App, or of a change
        self._server = ThreadingHTTPServer(("127.0.0.1", 0), self._handler())
        self._server.daemon_threads = True
        threading.Thread(target=self._server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()

    def client(self) -> mitac.MitacClient:
        client = mitac.MitacClient(f"http://127.0.0.1:{self._server.server_address[1]}")
        client.token, client.user_id = "token", "7"
        return client

    def drop(self) -> None:
        """Close the connection of the question that waits, from the side of the platform."""
        self._waiting.shutdown(socket.SHUT_RDWR)

    def stop(self) -> None:
        self.may_create.set()
        self.may_list.set()
        self._server.shutdown()
        self._server.server_close()

    def _do(self, method: str, path: str, query: dict, body: dict | None) -> tuple[int, object]:
        """Do one call for an agent, an App, the Space or an MCP server. It gives the status and the body."""
        if path == "/api/v1/spaces":
            return 200, {"spaces": [self.space]}
        if path == "/api/v1/identity/oauth/connectable":
            return 200, {"w1": [], "mcp": [{"server_id": item["id"], "server_name": item["mcp_name"],
                                            "connected": item["id"] in self.connected_mcps}
                                           for item in self.mcp_servers]}
        parts = path.split("/")[5:]   # after /api/v1/spaces/{space}
        kind, number, more = [*parts, "", "", ""][:3]
        if not kind:
            return 200, self.space
        if kind == "mcp_servers":
            if not number:
                return 200, self.mcp_servers
            return 200, {"tools": [one if isinstance(one, dict) else {"name": one} for one in self.mcp_tools.get(int(number), [])]}
        if kind == "providers":   # the list has no key and no models (Ch.13). The answer for one provider has both
            if not number:
                return 200, {"providers": [{"id": key, **{name: one[name] for name in ("name", "type", "base_url")}}
                                           for key, one in self.providers.items()]}
            if int(number) not in self.providers:
                return 404, {"detail": f"provider {number} not found", "error_type": "ResourceNotFound"}
            return 200, {"id": int(number), **self.providers[int(number)]}
        if kind == "apps" and path.endswith("/events"):
            return 200, {"userId": "7", "events": self.histories.get(path.split("/")[-2], [])}
        items = self.agents if kind == "agents" else self.apps
        if not number:
            if method == "GET":
                found = [self._basic(item) for item in items.values() if self._matches(item, query)]
                if kind == "agents" and "parent" in query:   # only the agents that an App has
                    parents = {app.get("parent_agent_id") for app in self.apps.values()}
                    found = [item for item in found if item["id"] in parents]
                total = {"total": self.agents_total} if kind == "agents" and self.agents_total is not None else {}
                return 200, {kind: found, **total}
            if any(item["name"] == body["name"] for item in items.values()):
                return 409, {"detail": f"{body['name']} already exists", "error_type": "DuplicateResourceError"}
            self._last_number = max([self._last_number, *self.agents, *self.apps]) + 1
            new = {**self.store(body), "id": self._last_number}
            items[new["id"]] = new
            return 200, new
        if method == "DELETE" and kind == "agents" and any(
                app.get("parent_agent_id") == int(number) for app in self.apps.values()):
            return 409, {"detail": "agent is in use", "error_type": "ResourceInUse"}
        if method == "DELETE" and int(number) in items:
            del items[int(number)]
            return 204, None
        item = items.get(int(number))
        parent = self.agents.get(item.get("parent_agent_id")) if item else None
        if item is None or more == "parent_agent" and parent is None:
            return 404, {"detail": f"{kind} {number} not found", "error_type": "ResourceNotFound"}
        if method == "PUT":
            model = [body.get(key) for key in ("provider_id", "model_name")]
            if (model[0] is None) != (model[1] is None):
                return 422, {"detail": "provider_id and model_name must be set together"}
            if model[0] is not None and model[0] not in self.providers:
                return 409, {"detail": "provider not found", "error_type": "InvalidRelationshipError"}
            item.update(self.store(body))
            for key in ("provider_id", "model_name"):   # a field with no value is not in the answer
                if item.get(key, "") is None:
                    del item[key]
        elif more == "attach_agent":
            if body["agent_id"] not in self.agents:
                return 404, {"detail": "agent not found", "error_type": "ResourceNotFound"}
            item["parent_agent_id"] = body["agent_id"]
        elif more == "detach_agents":   # all of them
            for key in ("parent_agent_id", "agents"):
                item.pop(key, None)
        elif more == "parent_agent":
            return 200, parent
        elif more != "health":
            if kind == "apps":   # the agents of the App. A test can put its own ones into the App
                parents = [parent] if parent else []
                item = {"agents": [{"id": one["id"], "name": one["name"]} for one in parents], **item}
                if item["agents"] is None:   # the platform does not say it
                    del item["agents"]
            return 200, item
        return 204, None

    @staticmethod
    def _basic(item: dict) -> dict:
        """A list has no instruction and no tools."""
        fields = ("id", "name", "description", "type", "template", "parent_agent_id")
        return {key: value for key, value in item.items() if key in fields}

    @staticmethod
    def _matches(item: dict, query: dict) -> bool:
        """The filter for the name also finds a part of the name: the documents do not say that it is exact."""
        return query.get("name", [""])[0] in item["name"] \
            and query.get("agent_id", [str(item.get("parent_agent_id"))])[0] == str(item.get("parent_agent_id"))

    def _handler(platform):
        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                path = urlsplit(self.path).path
                if path.endswith("/sessions"):
                    if not self.fails("sessions"):
                        app = re.search(r"/apps/(\d+)/", path)
                        self.send_json({"sessions": platform.chats.get(int(app[1]), []) if app else []})
                elif self.is_app_list(path):
                    platform.calls.append("apps")
                    platform.listing.set()
                    platform.may_list.wait(10)
                    self.answer("GET", path)
                else:
                    self.answer("GET", path)

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])) or b"{}")
                if self.path.endswith("/run_sse"):
                    if not self.is_lost(platform.lose_request, "POST", self.path) and not self.fails("run") and self.rewind(body):
                        platform.messages.append(body["new_message"])
                        platform.histories.setdefault(body["session_id"], []).append(message_event(body["new_message"]["parts"]))
                        platform.artifacts.setdefault(body["session_id"], []).extend(
                            image_names(platform.histories[body["session_id"]][-1]))
                        self.answer_question(body["new_message"]["parts"][0]["text"], body["session_id"])
                elif self.path.endswith("/sessions"):
                    if not self.fails("create"):
                        self.create(body["session_id"])
                else:
                    self.answer("POST", self.path, body)

            def do_PUT(self):
                self.answer("PUT", self.path, json.loads(self.rfile.read(int(self.headers["Content-Length"]))))

            @staticmethod
            def is_app_list(path):
                return re.fullmatch(r"/api/v1/spaces/\d+/apps", path) is not None

            def fails(self, *keys):
                """Send the failure of the test for this call, when there is one."""
                failure = next((platform.failures[key] for key in keys if key in platform.failures), None)
                if failure is None:
                    return False
                self.send_json(failure[1], failure[0])
                return True

            def answer(self, method, path, body=None):
                """Agents, Apps, the Space and its MCP servers."""
                if method == "GET":
                    platform.reads.append(self.path)
                if body is not None:
                    platform.sent.append((method, path, body))
                if self.fails(*[key for key in platform.failures
                                if isinstance(key, tuple) and key[0] == method and path.endswith(key[1])]):
                    return
                if self.is_lost(platform.lose_request, method, path):
                    return
                refused = platform.refuse(method, path, body)
                with platform._doing:
                    status, answer = refused \
                        or platform._do(method, path, parse_qs(urlsplit(self.path).query), body)
                if self.is_lost(platform.lose_answer, method, path):
                    return
                self.send_json(answer, status)

            def refuses_delete(self):
                """The rule of the test, or a lost call, for a Session or a file of a Session."""
                if self.is_lost(platform.lose_request, "DELETE", self.path):
                    return True
                refused = platform.refuse("DELETE", self.path, None)
                if refused:
                    self.send_json(refused[1], refused[0])
                return bool(refused)

            def is_lost(self, call, method, path):
                """Close the connection with no answer, when the test wants it for this call."""
                if call is None or method != call[0] or not path.endswith(call[1]):
                    return False
                self.close_connection = True
                self.connection.shutdown(socket.SHUT_RDWR)
                return True

            def create(self, session_id):
                platform.calls.append("create")
                platform.creating.set()
                platform.may_create.wait(10)
                if platform.app_gone or platform.login_gone:
                    self.send_error(401 if platform.login_gone else 404)
                    return
                platform.sessions.add(session_id)
                platform.created.append(session_id)
                self.send_json({"id": session_id})

            def send_json(self, body, status=200):
                data = b"" if status == 204 else json.dumps(body).encode()
                self.send_response(status)
                if platform.retry_after:
                    self.send_header("Retry-After", platform.retry_after)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def rewind(self, body):
                """The platform takes out the message with this id and all after it. False: it does not know the id (Ch.14)."""
                wanted = body.get("rewind_before_invocation_id")
                platform.rewinds.append(wanted)
                history = platform.histories.setdefault(body["session_id"], [])
                at = next((n for n, event in enumerate(history) if event.get("invocationId") == wanted), None) if wanted else 0
                if at is None:
                    error = {"error": f"Invocation ID not found: {wanted}", "error_type": "RewindInvocationNotFound"}
                    self.send_events(error, 404)
                elif wanted and platform.can_rewind:
                    del history[at:]
                return at is not None

            def send_events(self, event, status):
                self.send_response(status)
                self.send_header("Content-Type", "text/event-stream")
                self.end_headers()
                self.wfile.write(f"data: {json.dumps(event)}\n\n".encode())

            def refuses(self, session):
                """The model gets all images of the Session with each message."""
                history = platform.histories[session]
                if not any(platform.refuses_image(part["inlineData"]) for event in history if event["author"] == "user"
                           for part in event["content"]["parts"] if "inlineData" in part):
                    return False
                history.append({"author": "a", "invocationId": history[-1]["invocationId"], "content": {"role": "model", "parts": []}})
                self.send_events(platform.refusal, platform.refusal_status)
                return True

            def answer_question(self, question, session):
                platform.calls.append("run")
                platform.questions.append(question)
                reply = platform.reply
                time.sleep(platform.reply_after)
                platform.on_question()
                if self.refuses(session):
                    return
                if reply != SILENT:
                    self.send_response(200)
                    self.send_header("Content-Type", "text/event-stream")
                    self.end_headers()
                    for event in platform.events:
                        self.wfile.write(f"data: {json.dumps(event)}\n\n".encode())
                platform.asked.set()
                if reply == COMPLETE:
                    return
                platform._waiting = self.connection
                self.connection.settimeout(10)
                try:
                    ended = self.rfile.read(1) == b""
                except TimeoutError:
                    ended = False
                except ConnectionError:
                    ended = True
                if ended:
                    platform.closed.set()

            def do_DELETE(self):
                if re.fullmatch(r"/api/v1/spaces/\d+/(apps|agents)/\d+", self.path):
                    platform.sent.append(("DELETE", self.path, {}))
                    self.answer("DELETE", self.path)
                    return
                if "/artifacts/" in self.path:
                    session, name = [unquote(self.path.split("/")[number]) for number in (-3, -1)]
                    platform.calls.append(f"delete {name}")
                    if not self.refuses_delete():
                        platform.artifacts[session] = [one for one in platform.artifacts.get(session, []) if one != name]
                        self.send_json(None)   # also when there is no such file
                    return
                platform.calls.append("delete")
                if self.refuses_delete():
                    return
                platform.sessions.discard(self.path.rsplit("/", 1)[1])
                self.send_response(204)
                self.end_headers()
                platform.deleted.set()

            def log_message(self, *args):
                pass

        return Handler
