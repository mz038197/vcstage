"""vans-mcp on a local port, for the tests of a PEAS agent (docs/adr/0014). It sends no mail and no message: it only keeps the
calls and gives the answer that the test chose. The answers have the form of vans-mcp-server (src/vans_mcp_server/app.py).

fake_peas.py only calls a tool. The real MCP client of PEAS also asks who the server is and which tools it has."""

import base64
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from shell import peas_vans_mcp

PNG = b"\x89PNG\r\n\x1a\n" + b"a picture"
IMAGE = "\n[image: image/png]"   # peas-agent-core writes this in the place of an image


def blocks(text):
    """The content of an answer. An image is a block of its own."""
    found = [{"type": "text", "text": text.removesuffix(IMAGE)}]
    if text.endswith(IMAGE):
        found.append({"type": "image", "mimeType": "image/png", "data": base64.b64encode(PNG).decode()})
    return found


class FakeVansMcp:
    def __init__(self):
        self.calls = []        # (the name of a tool, its arguments)
        self.keys = set()      # the Authorization of the calls
        self.answers = {}      # {tool: the text of its answer, or a list with one for each call}
        self.files = {}        # {path: (status, headers, parts of the body)}. A part can be a function: it runs in its place
        self.asked = []        # (path, headers) of each GET
        self._server = ThreadingHTTPServer(("127.0.0.1", 0), self._handler())
        self._server.daemon_threads = True
        self.origin = f"http://127.0.0.1:{self._server.server_address[1]}"
        self.url = f"{self.origin}/mcp/"
        threading.Thread(target=self._server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()

    def image(self, data=PNG, token="one", status=200, origin=None, **headers):
        """Keep an image, and return the answer of generate_image for it (_image_text there)."""
        path = f"/generated-images/{token}"
        self.files[path] = status, headers, data if isinstance(data, list) else [data]
        return (f"已產生圖片（模型：fake）。\n下載網址（10 分鐘內有效，不需要金鑰）：{origin or self.origin}{path}\n"
                "建議檔名：image-20261225-101010.png" + IMAGE)

    def refusal(self, code, message, **more):
        return json.dumps({"error": code, "message": message, **more}, ensure_ascii=False)

    def about(self, asked):
        if asked["method"] == "initialize":
            return {"protocolVersion": asked["params"]["protocolVersion"], "capabilities": {"tools": {}},
                    "serverInfo": {"name": "vans_mcp_server", "version": "0"}}
        assert asked["method"] == "tools/list", asked
        return {"tools": [{"name": name, "description": name, "inputSchema": {"type": "object"}} for name in peas_vans_mcp.IDS]}

    def close(self):
        self._server.shutdown()
        self._server.server_close()

    def _handler(fake):
        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                asked = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                if "id" not in asked:   # a notification
                    self._send(202, {"Content-Length": "0"}, [])
                    return
                if asked["method"] != "tools/call":
                    self._answer(asked, fake.about(asked))
                    return
                call = asked["params"]
                fake.calls.append((call["name"], call["arguments"]))
                fake.keys.add(self.headers.get("Authorization"))
                text = fake.answers.get(call["name"], "{}")
                text = text.pop(0) if isinstance(text, list) else text
                self._answer(asked, {"content": blocks(text)})

            def _answer(self, asked, result):
                body = json.dumps({"jsonrpc": "2.0", "id": asked["id"], "result": result}).encode()
                self._send(200, {"Content-Type": "application/json", "Content-Length": str(len(body))}, [body])

            def do_GET(self):
                if self.path == "/mcp/":   # the MCP client asks for a stream of the server, and this one has none
                    self._send(405, {"Content-Length": "0"}, [])
                    return
                fake.asked.append((self.path, dict(self.headers)))
                self._send(*fake.files.get(self.path, (404, {}, [b"no"])))

            def _send(self, status, headers, parts):
                self.send_response(status)
                for name, value in headers.items():
                    self.send_header(name.replace("_", "-"), value)
                self.end_headers()
                try:
                    for part in parts:
                        part() if callable(part) else self.wfile.write(part)
                except OSError:
                    pass   # the other side left

            def log_message(self, *_words):
                pass
        return Handler
