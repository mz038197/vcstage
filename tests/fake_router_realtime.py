"""The WebSocket part of the fake router, for each live function (docs/adr/0015): GET /v1/realtime, or an address
below it, with an upgrade. What only one function has is in fake_router_captions.py, fake_router_call.py and
fake_router_translation.py.

As in vans_coding_router, it accepts the connection first and looks at the key after that, so "connected" is not "started".
A refusal is one error event, and then the close with 1008 and the code as its reason: _close_realtime in
src/presentation/fastapi/routers/api_router.py there. The events of the session have the form of the OpenAI Realtime API.

Before it relays anything, that router sends a session.update of its own to OpenAI, which only names the model
(_pump_client_to_upstream in src/infrastructure/gateways/realtime_proxy.py). It relays each answer. So the first
session.updated is not the answer to the settings of VCStage.

The router answers session.update by itself. The test says the other events: says().
"""

import base64
import json
import threading
import time
from types import SimpleNamespace
from urllib.parse import parse_qsl, urlsplit

from websockets.exceptions import ConnectionClosed
from websockets.server import ServerProtocol
from websockets.sync.server import ServerConnection

PATH = "/v1/realtime"
WAIT = 5   # seconds. A test that waits longer fails


class Realtime:
    """The connections that VCStage opened, the oldest first."""

    def __init__(self, own_words, functions):
        """functions: its kind of Connection for each function. Its name is the intent in the address ("" without one), or
        the path when that is not PATH."""
        self.functions = functions
        self.connections: list[Connection] = []
        self.refuses = None       # a code: the router refuses each new connection with it, before the start
        self.redirects = None     # an address: the router answers the upgrade with a redirect
        self.names_model = True   # False: a router that sends no session.update of its own
        self.starts = True        # False: no answer to the session.update of VCStage
        self.refuses_settings = None   # a code: OpenAI refuses the session.update of VCStage, and the connection stays open
        self.answers_close = True   # False: no answer to the session.close of VCStage (即時口譯)
        self.reads = True         # False: the router hangs after the start
        self.go_on = threading.Event()   # it ends the hanging
        self.own_words = own_words   # the message of a refusal: no page may get it
        self._changed = threading.Condition()
        self._server = SimpleNamespace(socket_closed=threading.Event())   # what ServerConnection asks of its server

    def connection(self, number=0):
        """Wait for this connection."""
        with self._changed:
            assert self._changed.wait_for(lambda: len(self.connections) > number, WAIT), "VCStage did not connect"
        return self.connections[number]

    def serve(self, sock, refusal_of):
        """One connection, from its first byte to its end. The caller has not read from sock. refusal_of(function,
        key, model) gives the code when the router refuses this key or this model."""
        http = ServerConnection(sock, ServerProtocol(), self._server, close_timeout=1)
        redirect = self.redirects

        def answer(connection, _request):
            if redirect is None:
                return None
            response = connection.respond(302, "")
            response.headers["Location"] = redirect
            return response

        http.handshake(process_request=answer)
        if http.response is None or http.response.status_code != 101:   # VCStage went away, or the redirect
            http.close_socket()
            return
        address = urlsplit(http.request.path)
        function = dict(parse_qsl(address.query)).get("intent", "") if address.path == PATH else address.path
        connection = self.functions.get(function, Connection)(http, self._changed)
        with self._changed:
            self.connections.append(connection)
            self._changed.notify_all()
        code = self.refuses or refusal_of(function, connection.key, connection.query.get("model"))
        if code:
            connection.fails(code, self.own_words)
        if self.reads:
            connection.read(self)
        else:   # a router that hangs: it answers the start, and then it takes nothing more
            connection.answer_the_start(self)
            self.go_on.wait(20)
            connection.drops()
            connection.closed.set()

    def stop(self):
        self.go_on.set()
        for connection in self.connections:
            connection.drops()


class Connection:
    """One connection. Each function can give its own session."""
    session_type = "realtime"
    sound_event = "input_audio_buffer.append"
    first_settings = {}   # the session after the session.update of the router itself

    def __init__(self, http, changed):
        self._http, self._changed = http, changed
        self.address = http.request.path
        self.headers = {name.lower(): value for name, value in http.request.headers.raw_items()}
        self.events: list[dict] = []        # what VCStage sent
        self.closed = threading.Event()     # set when the connection ended, from either side

    @property
    def query(self):
        return dict(parse_qsl(urlsplit(self.address).query))

    @property
    def key(self):
        return self.headers.get("authorization", "").removeprefix("Bearer ")

    def sent(self, kind):
        return [event for event in self.events if event["type"] == kind]

    @property
    def sound(self):
        return b"".join(base64.b64decode(event["audio"], validate=True) for event in self.sent(self.sound_event))

    def wait_for(self, ready):
        """Wait until ready() is true. It looks after each event of VCStage."""
        with self._changed:
            assert self._changed.wait_for(ready, WAIT), f"it did not happen. VCStage sent {[e['type'] for e in self.events]}"

    # --- what the router says

    def says(self, kind, **fields):
        self._http.send(json.dumps({"type": kind, "event_id": "event", **fields}))

    def error(self, code, message):
        self.says("error", error={"type": "invalid_request_error", "code": code, "message": message})

    def fails(self, code, message):
        """The router ends the session, as in _close_realtime."""
        self.error(code, message)
        self._http.close(1008, code)

    def drops(self):
        """The connection is lost, without a close."""
        self._http.close_socket()

    def is_read(self):
        """VCStage read all that the router said. It answers a ping only after it read what came before."""
        return self._http.ping().wait(WAIT)

    # --- what the router does by itself

    def name_the_model(self, realtime):
        """OpenAI answers the session.update of the router itself."""
        self.says("session.created", session={"type": self.session_type})
        if realtime.names_model:
            self.says("session.updated", session={"type": self.session_type, **self.first_settings})

    def answer_the_start(self, realtime):
        self.name_the_model(realtime)
        update = json.loads(self._http.recv())
        self.keep(update)
        self.says("session.updated", session=update["session"])

    def read(self, realtime):
        try:
            self.name_the_model(realtime)
            for message in self._http:
                self.take(json.loads(message), realtime)
        except ConnectionClosed:
            pass
        finally:
            self.ended_at = time.monotonic()
            self.closed.set()

    def take(self, event, realtime):
        """One event of VCStage. A function that has more events of its own adds them here."""
        self.keep(event)
        if event["type"] == "session.update" and realtime.refuses_settings:
            self.error(realtime.refuses_settings, realtime.own_words)
        elif event["type"] == "session.update" and realtime.starts:
            self.says("session.updated", session=event["session"])

    def keep(self, event):
        with self._changed:
            self.events.append(event)
            self._changed.notify_all()
