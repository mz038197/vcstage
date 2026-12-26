"""A clean Chrome that is signed in to Agent Builder with the test account, for 「連結」 of the hands-on test.

The program signs in with the API, and it puts the token that the platform gave into this Chrome, in the cookie that the
page of the platform uses. So no password goes to a page. The token is only in the memory: chrome.py says how."""

from __future__ import annotations

import json
import time
from contextlib import contextmanager
from typing import Iterator
from urllib.parse import urlsplit

import requests

from hands_on import chrome
from hands_on.chrome import BrowserError, Chrome
from hands_on.credential import Account

SIGN_IN = 30.0   # seconds for the page of the platform to show that the account is signed in
STAYS = 3.0      # seconds that it must stay signed in: the page can throw the token away after it opened

# Ask the platform who is signed in, as its own page does: the page keeps the token in this cookie. The token stays there.
# A sign-in form or another address means that the page did not take the token.
WHO = """
const token = document.cookie.split("; ").find(part => part.startsWith("access_token="));
if (!token || location.origin !== new URL(BASE).origin || document.readyState !== "complete") return false;
if ([...document.querySelectorAll("input[type=password]")].some(field => field.checkVisibility())) return false;
const answer = await fetch("/api/v1/users/me", {headers: {Authorization: "Bearer " + token.slice(13)}});
return answer.ok && (await answer.json()).email?.toLowerCase() === EMAIL.toLowerCase();
"""


@contextmanager
def signed_in(account: Account, token: str, then_open: str) -> Iterator[Chrome]:
    """Chrome with the test account. It tries one time, and it then opens one more tab."""
    who = WHO.replace("EMAIL", json.dumps(account.email)).replace("BASE", json.dumps(account.base_url))
    with chrome.opened() as browser:
        browser.call("Storage.setCookies", browserContextId=browser.context, cookies=[
            {"name": "access_token", "value": token, "url": account.base_url, "path": "/", "sameSite": "Lax",
             "secure": urlsplit(account.base_url).scheme == "https"}])
        page = browser.open(account.base_url)
        end = time.monotonic() + SIGN_IN
        while not browser.ask(page, who):
            if time.monotonic() > end:
                raise BrowserError("平台的網頁沒有用測試帳號登入。沒有再試。")
            time.sleep(0.2)
        time.sleep(STAYS)
        if not browser.ask(page, who):
            raise BrowserError("平台的網頁登入後又登出了。沒有再試。")
        browser.open(then_open)
        yield browser


def check_vcstage(account: Account, address: str) -> None:
    """Stop when the VCStage at this address is not signed in with the test account on the same platform."""
    try:
        status = requests.get(f"{address}api/status", timeout=10, proxies={"http": ""}).json()
        found = (status["mock"], status["logged_in"], status["base_url"], status["email"].lower())
    except (requests.RequestException, KeyError, TypeError, AttributeError):
        raise BrowserError(f"{address} 沒有可以檢查帳號的 VCStage。請先啟動 python -m hands_on，兩個指令用同一個 --port。") from None
    if found != (False, True, account.base_url, account.email.lower()):
        raise BrowserError(f"{address} 的 VCStage 登入的不是測試帳號。沒有打開瀏覽器。")
