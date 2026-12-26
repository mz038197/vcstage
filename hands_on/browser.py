"""A clean Chrome that is signed in to Agent Builder with the test account, for 「連結」 of the hands-on test.

It uses its own folder of browser data and never the profile of Vans. The folder is deleted when the window closes.
The password goes from the memory to the sign-in page through the DevTools connection of this Chrome: not into the
command, a log or a file. It uses websockets, which VCStage already has, so students get no new package."""

from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
import time
import winreg
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator
from urllib.parse import urlsplit

import requests
from websockets.exceptions import WebSocketException
from websockets.sync.client import connect

from hands_on.credential import Account

FOLDER = Path(tempfile.gettempdir()) / "vcstage-hands-on-browser"   # one name, so the next start finds what a stop left
WAIT = 30.0   # seconds for Chrome, for the sign-in page, and for the page after it
FLAGS = ["--no-first-run", "--no-default-browser-check", "--disable-background-mode", "--disable-sync",
         "--disable-extensions", "--remote-debugging-port=0"]
# Chrome must not offer to save the password
PREFERENCES = {"credentials_enable_service": False, "profile": {"password_manager_enabled": False}}

# The fields that a person can fill in now. Only an Email and a password: another field can be an invitation code.
FIELDS = """
const fields = [...document.querySelectorAll("input, textarea")].filter(field => field.checkVisibility()
  && !["hidden", "checkbox", "radio", "button", "submit", "image", "reset"].includes(field.type));
const password = fields.find(field => field.type === "password"), name = fields.find(field => field.type !== "password");
const ready = location.origin === ORIGIN && fields.length === 2 && !!password && !!name;
"""

# Ask the platform who is signed in, as its own page does: the page keeps the token in this cookie. The token stays there.
# The words on the page are not enough: a page that asks for a code can also show the Email.
WHO = """
const token = document.cookie.split("; ").find(part => part.startsWith("access_token="));
if (!token) return false;
const answer = await fetch("/api/v1/users/me", {headers: {Authorization: "Bearer " + token.slice(13)}});
return answer.ok && (await answer.json()).email?.toLowerCase() === EMAIL.toLowerCase();
"""


class BrowserError(Exception):
    """The browser is not signed in. The text is for a person and never has words of the page."""


@contextmanager
def signed_in(account: Account, then_open: str) -> Iterator[subprocess.Popen]:
    """Chrome with the test account. It tries one time, and it then opens one more tab. At the end it closes Chrome and deletes its data."""
    delete_data()
    (FOLDER / "Default").mkdir(parents=True)
    (FOLDER / "Default" / "Preferences").write_text(json.dumps(PREFERENCES), encoding="utf-8")
    chrome = None
    try:
        chrome = subprocess.Popen([chrome_path(), *FLAGS, f"--user-data-dir={FOLDER}", "about:blank"],
                                  stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            _sign_in(account, then_open)
        except (OSError, WebSocketException):
            raise BrowserError("Chrome 沒有回應，或視窗被關掉了。") from None
        yield chrome
    finally:
        if chrome is not None:
            chrome.kill()
            chrome.wait()
        delete_data()


def delete_data() -> None:
    """Delete the folder. Chrome keeps the file "lockfile" there while it runs, so an open browser stays as it is."""
    end = time.monotonic() + 10
    while FOLDER.exists():
        if not (FOLDER / "lockfile").exists():
            shutil.rmtree(FOLDER, ignore_errors=True)   # the last processes of Chrome can hold a file for a moment
        if time.monotonic() > end:
            raise BrowserError(f"瀏覽器資料還在：{FOLDER}。請先關掉測試用的 Chrome 視窗。")
        time.sleep(0.1)


def chrome_path() -> str:
    for root in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
        try:
            return winreg.QueryValue(root, r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\chrome.exe")
        except FileNotFoundError:
            pass
    raise BrowserError("這台電腦沒有 Chrome。")


def _sign_in(account: Account, then_open: str) -> None:
    address = urlsplit(account.base_url)
    # "origin" of the page has no default port and only small letters
    port = "" if address.port in (None, {"http": 80, "https": 443}[address.scheme]) else f":{address.port}"
    origin = json.dumps(f"{address.scheme}://{address.hostname}{port}")
    form = FIELDS.replace("ORIGIN", origin)
    with connect(_page_address(), proxy=None, max_size=None) as socket:
        page = _Page(socket)
        page.call("Network.enable")
        page.call("Page.navigate", url=account.base_url)
        if not page.until(f"{form} return ready;"):
            raise BrowserError("沒有看到只有 Email 和密碼的登入畫面。沒有輸入密碼。")
        for field, words in (("name", account.email), ("password", account.password)):
            # the page is checked again before each field, so the password goes to no other page
            if not page.ask(f"{form} if (!ready) return false; {field}.focus(); {field}.select();"
                            f" return document.activeElement === {field};"):
                raise BrowserError("登入畫面變了。沒有登入。")
            page.call("Input.insertText", text=words)
        page.call("Input.dispatchKeyEvent", type="keyDown", key="Enter", code="Enter", windowsVirtualKeyCode=13, text="\r")
        page.call("Input.dispatchKeyEvent", type="keyUp", key="Enter", code="Enter", windowsVirtualKeyCode=13)
        if not page.until(f"{form} return location.origin === {origin} && !password;"):
            said = f"平台回答 {page.login_status}" if page.login_status else "平台沒有回答，或沒有送出"
            raise BrowserError(f"登入畫面還在（{said}）。沒有再試。")
        if not page.until(WHO.replace("EMAIL", json.dumps(account.email))):
            raise BrowserError("登入畫面不見了，但是平台沒有說這是測試帳號。可能要驗證碼。沒有再試。")
        page.call("Target.createTarget", url=then_open)


def _page_address() -> str:
    """The DevTools address of the first tab. Chrome writes its port into a file when it is ready."""
    end = time.monotonic() + WAIT
    while time.monotonic() < end:
        try:
            port = (FOLDER / "DevToolsActivePort").read_text(encoding="utf-8").split()[0]
            tabs = requests.get(f"http://127.0.0.1:{port}/json/list", timeout=5, proxies={"http": ""}).json()
            return next(tab["webSocketDebuggerUrl"] for tab in tabs if tab["type"] == "page")
        except (OSError, IndexError, StopIteration):   # requests.RequestException is an OSError
            time.sleep(0.1)
    raise BrowserError("Chrome 沒有打開。")


class _Page:
    def __init__(self, socket):
        self.socket, self.number = socket, 0
        self.login_status: int | None = None   # only the number: the answer itself can have a token

    def call(self, method: str, **values) -> dict:
        """One DevTools call. An error does not repeat the values: one of them can be the password."""
        self.number += 1
        self.socket.send(json.dumps({"id": self.number, "method": method, "params": values}))
        while True:
            answer = json.loads(self.socket.recv(timeout=WAIT))   # TimeoutError is an OSError
            if answer.get("method") == "Network.responseReceived":
                response = answer["params"]["response"]
                if urlsplit(response["url"]).path.endswith("/auth/login"):
                    self.login_status = response["status"]
            if answer.get("id") == self.number:
                if "error" in answer:
                    raise BrowserError(f"Chrome 不接受 {method}。")
                return answer["result"]

    def ask(self, script: str) -> bool:
        """What the script returns. False also while the page changes."""
        try:
            answer = self.call("Runtime.evaluate", expression=f"(async () => {{ {script} }})()", awaitPromise=True,
                               returnByValue=True)
        except BrowserError:
            return False
        return answer["result"].get("value") is True

    def until(self, script: str) -> bool:
        end = time.monotonic() + WAIT
        while not self.ask(script):
            if time.monotonic() > end:
                return False
            time.sleep(0.2)
        return True
