"""The OAuth part of the fake router, for 連結 (docs/adr/0014). It refuses what vans_coding_router refuses:
src/application/use_cases/oauth_clients.py and oauth_use_case.py, and routers/oauth_router.py there.
A real person agrees on a page. Here the test does it: browser_agrees() gives the address that the router sends the browser to.
"""

import base64
import hashlib
import json
import re
import secrets
import time
from urllib.parse import parse_qsl, urlencode, urlsplit

LINKED_KEY = "fake-linked-key-7"
DESCRIPTION = "router-own-description"   # the error_description of each refusal: no page may get it
PKCE = re.compile(r"[A-Za-z0-9\-._~]{43,128}")
LOOPBACK = ("127.0.0.1", "localhost")


class OAuth:
    def __init__(self, issuer):
        self.issuer = issuer
        self.key, self.expires_in = LINKED_KEY, 5400
        self.clients, self.codes = {}, {}
        self.usable = True        # False: the class session ended, or the student may not use the key
        self.broken = None        # (status, body) for the next questions to /oauth/ and /v1/auth/check
        self.registered, self.exchanged, self.checked = [], [], 0
        self.during_exchange = lambda: None

    # --- the entries

    def post(self, path, headers, body):
        """(status, JSON), or None when the path is not here."""
        if path not in ("/oauth/register", "/oauth/token"):
            return None
        if self.broken:
            return self.broken
        if path == "/oauth/register":
            return self._register(json.loads(body))
        assert headers["content-type"] == "application/x-www-form-urlencoded"
        return self._token(parse_qsl(body.decode(), keep_blank_values=True), headers)

    def get(self, path, headers):
        if path != "/v1/auth/check":
            return None
        self.checked += 1
        if self.broken:
            return self.broken
        if headers.get("Authorization") == f"Bearer {self.key}" and self.usable:
            return 200, {"valid": True, "key_prefix": "fake", "session_id": 1, "class_id": 1}
        return 401, {"error": {"message": DESCRIPTION, "type": "invalid_request_error", "param": None, "code": "api_key_expired"}}

    def _register(self, asked):
        uris = asked.get("redirect_uris")
        if not isinstance(uris, list) or not 1 <= len(uris) <= 5 or not all(is_loopback(uri) for uri in uris):
            return refused(400, "invalid_redirect_uri")
        lists = (("grant_types", "authorization_code"), ("response_types", "code"))
        if (len(asked.get("client_name", "")) > 64 or set(asked.get("scope", "student key").split()) != {"student", "key"}
                or asked.get("token_endpoint_auth_method") not in (None, "none")
                or any(needed not in asked.get(name, [needed]) for name, needed in lists)):
            return refused(400, "invalid_client_metadata")
        client_id = f"rc_{secrets.token_urlsafe(24)}"
        self.clients[client_id] = uris
        self.registered.append(asked)
        return 201, {"client_id": client_id, "client_id_issued_at": int(time.time()), "client_name": asked.get("client_name"),
                     "redirect_uris": uris, "scope": "student key", "token_endpoint_auth_method": "none",
                     "grant_types": ["authorization_code", "refresh_token"], "response_types": ["code"]}

    def _token(self, pairs, headers):
        form = dict(pairs)
        self.exchanged.append(form)
        if len(form) != len(pairs):
            return refused(400, "invalid_request")
        if "authorization" in headers or form.get("client_id") not in self.clients:
            return refused(401, "invalid_client")
        if form.get("grant_type") != "authorization_code":
            return refused(400, "unsupported_grant_type")
        if not form.get("code") or not form.get("code_verifier"):
            return refused(400, "invalid_request")
        grant = self.codes.pop(form["code"], None)   # one time, also when the rest is wrong
        if not grant or grant["client_id"] != form["client_id"] or time.time() >= grant["ends_at"]:
            return refused(400, "invalid_grant")
        if form.get("redirect_uri") != grant["redirect_uri"] or not self.usable:
            return refused(400, "invalid_grant")
        digest = base64.urlsafe_b64encode(hashlib.sha256(form["code_verifier"].encode()).digest()).rstrip(b"=").decode()
        if not PKCE.fullmatch(form["code_verifier"]) or digest != grant["code_challenge"]:
            return refused(400, "invalid_grant")
        self.during_exchange()
        return 200, {"access_token": self.key, "token_type": "Bearer", "expires_in": self.expires_in, "scope": "student key",
                     "refresh_token": "fake-refresh-token"}

    # --- the page of the router

    def _request(self, url):
        parts, pairs = urlsplit(url), parse_qsl(urlsplit(url).query, keep_blank_values=True)
        asked = dict(pairs)
        assert f"{parts.scheme}://{parts.netloc}{parts.path}" == f"{self.issuer}/oauth/authorize"
        assert len(asked) == len(pairs)
        back = urlsplit(asked["redirect_uri"])
        assert any((back.hostname, back.path) == (known.hostname, known.path)   # any port
                   for known in map(urlsplit, self.clients[asked["client_id"]])) and is_loopback(asked["redirect_uri"])
        assert asked["response_type"] == "code" and set(asked["scope"].split()) == {"student", "key"}
        assert asked["code_challenge_method"] == "S256" and PKCE.fullmatch(asked["code_challenge"])
        assert len(asked["state"]) <= 2048
        return asked

    def browser_agrees(self, url, seconds=60):
        """The student typed the invite code. The code of the answer works one time, for 60 seconds."""
        asked, code = self._request(url), secrets.token_urlsafe(24)
        self.codes[code] = {**asked, "ends_at": time.time() + seconds}
        return f"{asked['redirect_uri']}?" + urlencode({"code": code, "state": asked["state"], "iss": self.issuer})

    def browser_refuses(self, url, error="access_denied"):
        asked = self._request(url)
        return f"{asked['redirect_uri']}?" + urlencode(
            {"error": error, "error_description": DESCRIPTION, "state": asked["state"], "iss": self.issuer})


def is_loopback(uri):
    parts = urlsplit(uri)
    return parts.scheme == "http" and parts.hostname in LOOPBACK and not parts.username and "#" not in uri


def refused(status, error):
    return status, {"error": error, "error_description": DESCRIPTION}
