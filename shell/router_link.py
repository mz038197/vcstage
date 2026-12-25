"""連結: the student gives VCStage a 課堂金鑰 with the invite code of the teacher (docs/adr/0014).

VCStage registers at the router as a program on this computer (router ADR 0106), and the student agrees on the page of the
router. The router sends the browser back to RETURN_PATH on the port of the 確認視窗 (agent_window.py) with a code, and
VCStage exchanges the code for the key, with PKCE S256. The return counts one time, and only for the newest 連結.

The key is in .vcstage/router-link.json, which is not in git. The other parts of VCStage ask linked_key(), and they call
key_refused() when the router answers 401. A refusal of vans-mcp does not count: the PEAS program gets it, and the agent goes on
without these tools. The key must not get into an answer, an address, a log or an error: so this file never shows a text of the
router, and each error of requests ends here.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlencode

import requests

from . import ai
from .agent_files import read_json, write_json
from .agent_work import Stop

RETURN_PATH = "/link/return"
SCOPE = "student key"
LIMIT_SECONDS = 15 * 60    # from 連結 to the return. The page of the router waits 10 minutes for a login
ROUTER_SECONDS = 15        # how long one question to the router can take
OK, NONE, EXPIRED, UNKNOWN = "ok", "none", "expired", "unknown"   # the words of step 3 (AUTH_STATE in settings.js)
WHERE = "請打開「連線設定」，在第 3 步的 vans-mcp 按「連結」。"
WHY = {
    NONE: f"還沒連結 vans-mcp。{WHERE}",
    EXPIRED: f"課堂金鑰不能用了，可能已經下課。上課時{WHERE}",
}
ELSEWHERE = "同一個資料夾已經開著另一個 VCStage。請到先開的那一個按「連結」。"
NETWORK = "連不到 router。請檢查網路，再按一次「連結」。"
FAILED = "連結沒有成功。請回到 VCStage，再按一次「連結」。還是不行就問老師。"
NOT_THIS_ONE = "這不是剛才開始的那一次連結，或已經用過了。如果 VCStage 第 3 步已經是綠燈，就不用再做什麼。不是的話，請再按一次「連結」。"
LOCK = threading.Lock()   # for the file of the key


@dataclass(frozen=True)
class Linked:
    """key: the 課堂金鑰 when state is ok. In all other cases it is None, and problem says why, for the student."""
    state: str   # ok | none | expired
    key: str | None = field(default=None, repr=False)
    problem: str | None = None


def path(root: Path) -> Path:
    return root / ".vcstage" / "router-link.json"


def linked_key(root: Path) -> Linked:
    """The linked key that works now, as far as this computer knows. It asks nobody. It never looks at .env."""
    try:
        data = read_json(path(root), lambda _data: True) or {}
    except OSError:
        data = {}
    key, ends_at = data.get("key"), data.get("ends_at")
    if data.get("stopped") is True:
        return Linked(EXPIRED, problem=WHY[EXPIRED])
    if not is_key(key) or type(ends_at) not in (int, float):
        return Linked(NONE, problem=WHY[NONE])
    return Linked(OK, key) if time.time() < ends_at else Linked(EXPIRED, problem=WHY[EXPIRED])


def key_refused(root: Path, key: str) -> None:
    """Somebody got a 401 with this key. From now on linked_key() says expired, until the next 連結.
    An answer to an older key changes nothing. A 403 is not for here: the key itself is good then."""
    with LOCK:
        if linked_key(root).key == key:
            write_json(path(root), {"stopped": True})


def check(root: Path) -> str:
    """The state for the light of step 3. It asks the router if the key still works (docs/adr/0003)."""
    linked = linked_key(root)
    if linked.key is None:
        return linked.state
    try:
        status = ask("GET", "/v1/auth/check", key=linked.key).status_code
    except Stop:
        return UNKNOWN
    if status == 401:
        try:
            key_refused(root, linked.key)
        except OSError:
            return EXPIRED
    return linked_key(root).state if status in (200, 401) else UNKNOWN


# --- 連結 and 撤銷


@dataclass(frozen=True)
class Attempt:
    """One 連結, from the button to the key. It is only in the memory."""
    client_id: str
    return_url: str
    state: str = field(default_factory=lambda: secrets.token_urlsafe(32), repr=False)
    verifier: str = field(default_factory=lambda: secrets.token_urlsafe(48), repr=False)
    started: float = field(default_factory=time.monotonic)


class RouterLink:
    def __init__(self):
        self._lock = threading.Lock()
        self._waits: Attempt | None = None   # the newest 連結. Its return did not come yet
        self._newest: Attempt | None = None   # it stays until its key is in the file, so 撤銷 and a new 連結 can stop it

    def start(self, return_url: str) -> str:
        """Begin a 連結. It gives the address of the page of the router. The one before it does not count any more."""
        attempt = Attempt(register(return_url), return_url)
        with self._lock:
            self._waits = self._newest = attempt
        challenge = base64.urlsafe_b64encode(hashlib.sha256(attempt.verifier.encode()).digest()).rstrip(b"=").decode()
        return f"{router()}/oauth/authorize?" + urlencode({
            "response_type": "code", "client_id": attempt.client_id, "redirect_uri": return_url, "scope": SCOPE,
            "state": attempt.state, "code_challenge": challenge, "code_challenge_method": "S256"})

    def finish(self, root: Path, query: list[tuple[str, str]]) -> None:
        """The browser came back from the router. It writes the key, or raises Stop with a text for the student."""
        given = dict(query)
        attempt = self._take(given) if len(given) == len(query) else None   # a name that comes twice is not from the router
        if attempt is None:
            raise Stop("not_this_link", NOT_THIS_ONE)
        if given.get("error") == "access_denied":
            raise Stop("denied", "你沒有同意，所以沒有連結。要用的話，請回到 VCStage，再按一次「連結」。")
        if "error" in given or not given.get("code"):
            raise Stop("failed", FAILED)
        data = exchange(attempt, given["code"])
        with self._lock:
            if self._newest is not attempt:
                raise Stop("not_this_link", NOT_THIS_ONE)
            try:
                with LOCK:
                    write_json(path(root), data)
            except OSError:
                raise Stop("not_written", "寫不了 .vcstage 資料夾，所以沒有連結。請關掉正在使用它的程式，再按一次「連結」。") from None
            self._newest = None

    def _take(self, given: dict[str, str]) -> Attempt | None:
        """The 連結 that this return belongs to, one time only. A wrong return does not use it up."""
        with self._lock:
            attempt = self._waits
            if (attempt is None or time.monotonic() - attempt.started >= LIMIT_SECONDS
                    or not hmac.compare_digest(given.get("state", "").encode(), attempt.state.encode())
                    or given.get("iss") != router()):
                return None
            self._waits = None
            return attempt

    def revoke(self, root: Path) -> None:
        """撤銷: delete the key on this computer. The router has no entry that ends the key itself."""
        with self._lock:
            self._waits = self._newest = None   # a 連結 that is half done must not bring a key back
            try:
                with LOCK:
                    path(root).unlink(missing_ok=True)
            except OSError:
                raise Stop("not_written", "刪不掉這台電腦上的金鑰。請關掉正在使用 .vcstage 資料夾的程式，再試一次。") from None


# --- the router


def router() -> str:
    """The address of the router, which is also its name (iss) in the return."""
    return ai.ROUTER.removesuffix("/v1")


def register(return_url: str) -> str:
    """The client_id. The router keeps nothing for it, so each 連結 registers again: an old client_id can stop."""
    answer = ask("POST", "/oauth/register", json={
        "client_name": "VCStage", "redirect_uris": [return_url], "scope": SCOPE, "token_endpoint_auth_method": "none",
        "grant_types": ["authorization_code"], "response_types": ["code"]})
    client_id = object_in(answer).get("client_id") if answer.status_code == 201 else None
    if not isinstance(client_id, str) or not client_id:
        raise Stop("failed", "router 沒有接受連結。請過一下再按一次「連結」，還是不行就問老師。")
    return client_id


def exchange(attempt: Attempt, code: str) -> dict:
    """The code for the key: what goes into the file. The refresh token does not go there: it gives only the same key,
    and it ends at the same time."""
    asked_at = time.time()
    answer = ask("POST", "/oauth/token", data={
        "grant_type": "authorization_code", "code": code, "redirect_uri": attempt.return_url,
        "client_id": attempt.client_id, "code_verifier": attempt.verifier})
    data = object_in(answer)
    if answer.status_code == 400 and data.get("error") == "invalid_grant":
        raise Stop("refused", "router 沒有給金鑰。可能是等太久，或這堂課現在不能用。請回到 VCStage，再按一次「連結」。")
    key, seconds = data.get("access_token"), data.get("expires_in")
    if (answer.status_code != 200 or not is_key(key) or type(seconds) is not int
            or set(str(data.get("scope")).split()) != set(SCOPE.split())):
        raise Stop("failed", FAILED)
    return {"key": key, "ends_at": asked_at + seconds}


def ask(method: str, where: str, key: str | None = None, **content) -> requests.Response:
    def with_key(request):   # an auth of our own, so that requests does not take an account from .netrc
        if key is not None:
            request.headers["Authorization"] = f"Bearer {key}"
        return request

    try:
        return requests.request(method, router() + where, auth=with_key, timeout=ROUTER_SECONDS,
                                allow_redirects=False, **content)   # the key and the code go to no other address
    except requests.RequestException:   # from None: the error has the request in it
        raise Stop("network", NETWORK) from None


def object_in(answer: requests.Response) -> dict:
    try:
        data = answer.json()
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def is_key(key) -> bool:
    """It can go into a header. If not, an error of requests would show it."""
    return isinstance(key, str) and bool(key) and key.isascii() and key.isprintable() and " " not in key
