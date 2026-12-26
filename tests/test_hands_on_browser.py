"""python -m hands_on browser: a clean Chrome that is signed in with the test account, for 「連結」 (VC-647).

These tests open the real Chrome without a window. The platform, its pages, VCStage, the account, the password and the
token are fake."""

import json
import subprocess
import sys
import threading
import time
from pathlib import Path
from urllib.parse import urlsplit

import pytest
from test_hands_on import EMAIL, PASSWORD, Platform, save, target  # noqa: F401  (target is a fixture)

from hands_on import __main__ as hands_on
from hands_on import browser, chrome
from shell import server

REPO = Path(__file__).resolve().parent.parent
TOKEN = "fake-token-only-for-tests"
SIGNED_IN = "<header>Vans測試</header>"
FORM = '<form><input type="email"><input type="password"><button>登入</button></form>'
# the page throws the token away right after the first answer about who is signed in
SIGNS_OUT = SIGNED_IN + """<script>
const real = window.fetch;
window.fetch = async (...words) => {
  const answer = await real(...words);
  document.cookie = "access_token=; Max-Age=0";
  return answer;
};
</script>"""


class Web(Platform):
    """A platform with a page, and also a VCStage: status is what its /api/status says."""

    def __init__(self):
        super().__init__()
        self.page, self.me = SIGNED_IN, EMAIL   # me: the account that the token is of
        self.status = None
        self.cookies = []      # the Cookie header of each page that a browser opened
        self.opened = threading.Event()

    def account(self, method, path, body):
        answer = super().account(method, path, body)
        if path == "/api/v1/auth/login" and answer[0] == 200:
            return 200, {**answer[1], "access_token": TOKEN}
        return answer

    def _handler(web):
        class Handler(super()._handler()):
            def do_GET(self):
                if self.path == "/api/status" and web.status is not None:
                    return self.send_json(web.status)
                if "Sec-Fetch-Mode" not in self.headers:   # a program, not a browser
                    return super().do_GET()
                if self.path == "/api/v1/users/me":
                    known = self.headers.get("Authorization") == f"Bearer {TOKEN}"
                    return self.send_json({"email": web.me} if known else {}, 200 if known else 401)
                if self.path == "/":
                    web.cookies.append(self.headers.get("Cookie"))
                    web.opened.set()
                page = web.page.encode()
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(page)))
                self.end_headers()
                self.wfile.write(page)

        return Handler


@pytest.fixture
def platform():
    platform = Web()
    yield platform
    platform.stop()


@pytest.fixture
def vcstage(platform):
    vcstage = Web()
    vcstage.status = {"mock": False, "logged_in": True, "email": EMAIL, "base_url": platform.client().base}
    yield vcstage
    vcstage.stop()


@pytest.fixture
def commands(tmp_path, monkeypatch):
    """The commands that start Chrome."""
    commands = []
    real = chrome._start

    def start(read, write):
        process = real(read, write)
        commands.append(process.args)
        return process

    monkeypatch.setattr(server, "MOCK", False)
    monkeypatch.setattr(chrome, "FOLDER", tmp_path / "chrome")
    monkeypatch.setattr(chrome, "FLAGS", [*chrome.FLAGS, "--headless=new"])
    monkeypatch.setattr(chrome, "_start", start)
    monkeypatch.setattr(browser, "STAYS", 1.0)
    return commands


def run(vcstage):
    hands_on.main(["browser", "--port", str(urlsplit(vcstage.client().base).port)])


def stops(vcstage, monkeypatch, words):
    """The command stops with these words, and it leaves no browser data."""
    if "登出" not in words:   # that page must sign in first, so it has the full time
        monkeypatch.setattr(browser, "SIGN_IN", 3.0)
    with pytest.raises(SystemExit, match=words) as stop:
        run(vcstage)
    assert PASSWORD not in str(stop.value) and TOKEN not in str(stop.value)
    assert not chrome.FOLDER.exists()


def test_chrome_opens_signed_in_until_the_person_closes_the_tabs(target, platform, vcstage, commands, monkeypatch,  # noqa: F811
                                                                 capsys):
    save(platform)
    real = chrome.Chrome.wait
    seen = {}

    def close_the_tabs(self):
        assert vcstage.opened.wait(10)   # VCStage is in the second tab
        seen["port"] = (chrome.FOLDER / "DevToolsActivePort").exists()
        for tab in self.call("Target.getTargets")["targetInfos"]:
            if tab.get("browserContextId") == self.context:
                self.call("Target.closeTarget", targetId=tab["targetId"])
        real(self)

    monkeypatch.setattr(chrome.Chrome, "wait", close_the_tabs)
    run(vcstage)

    out = "".join(capsys.readouterr())
    assert "登入的是測試帳號" in out and "登入資料也刪掉了" in out
    assert platform.logins == 1 and platform.cookies == [f"access_token={TOKEN}"]
    assert not chrome.FOLDER.exists()
    command = json.dumps(commands, ensure_ascii=False)
    assert PASSWORD not in out + command and TOKEN not in out + command
    assert f"--user-data-dir={chrome.FOLDER}" in commands[0]   # not the profile of Vans
    assert not seen["port"] and "remote-debugging-port" not in command   # no other program can control it


@pytest.mark.parametrize("change", [{"email": "somebody@example.com"}, {"base_url": "http://127.0.0.1:1"},
                                    {"logged_in": False}, {"mock": True}, {"email": None}])
def test_a_vcstage_with_another_account_opens_no_browser(target, platform, vcstage, commands, monkeypatch, change):  # noqa: F811
    save(platform)
    vcstage.status.update(change)
    stops(vcstage, monkeypatch, "VCStage")
    assert commands == [] and platform.logins == 0


def test_an_account_with_another_space_opens_no_browser(target, platform, vcstage, commands, monkeypatch):  # noqa: F811
    save(platform)
    platform.spaces = [*platform.spaces, {"id": 3, "name": "第 1 組"}]
    stops(vcstage, monkeypatch, "只能進「Vans測試」")
    assert commands == []


@pytest.mark.parametrize("page, me, words", [
    (SIGNED_IN, "somebody@example.com", "沒有用測試帳號登入"),
    (FORM, EMAIL, "沒有用測試帳號登入"),   # the page did not take the token
    (SIGNS_OUT, EMAIL, "又登出了"),
])
def test_it_stops_when_the_page_is_not_signed_in(target, platform, vcstage, commands, monkeypatch, page, me, words):  # noqa: F811
    save(platform)
    platform.page, platform.me = page, me
    stops(vcstage, monkeypatch, words)
    assert platform.logins == 1 and vcstage.cookies == []   # it does not try again, and it opens no VCStage


@pytest.mark.parametrize("command", [["taskkill", "/F", "/PID"], ["taskkill", "/T", "/F", "/PID"]])
def test_a_stop_by_force_leaves_no_chrome_and_no_data(platform, tmp_path, command):
    folder = tmp_path / "chrome"
    code = f"""
import sys, time
from pathlib import Path
from hands_on import browser, chrome
from hands_on.credential import Account
chrome.FOLDER = Path({str(folder)!r})
chrome.FLAGS.append("--headless=new")
base = {platform.client().base!r}
with browser.signed_in(Account(base, {EMAIL!r}, "x"), {TOKEN!r}, base):
    import os
    print(os.getpid(), flush=True)
    time.sleep(60)
"""
    with subprocess.Popen([sys.executable, "-c", code], cwd=REPO, stdout=subprocess.PIPE, text=True) as program:
        number = program.stdout.readline().strip()
        assert number and (folder / "lockfile").exists()
        # no check of its answer: a child that ends by itself in this moment is an error for taskkill
        subprocess.run([*command, number], capture_output=True)
        end = time.monotonic() + 20
        while folder.exists() and time.monotonic() < end:   # Windows keeps "lockfile" while Chrome runs
            time.sleep(0.1)
    assert not folder.exists()


def test_chrome_writes_no_cookie_into_a_file(platform, commands):
    """Chrome writes its cookies when it closes by itself. Their names are plain text there."""
    base = platform.client().base
    with chrome.opened() as clean:
        clean.call("Storage.setCookies", browserContextId=clean.context,
                   cookies=[{"name": "access_token", "value": TOKEN, "url": base}])
        clean.open(base)
        assert platform.opened.wait(10) and platform.cookies == [f"access_token={TOKEN}"]
        clean.call("Browser.close")
        clean.process.wait(20)
        files = [path for path in chrome.FOLDER.rglob("*") if path.is_file()]
        found = [(path, content(path)) for path in files]
        assert found and not [path for path, data in found if b"access_token" in data or TOKEN.encode() in data]


def content(path):
    """The last helper programs of Chrome can still hold or delete a file for a moment."""
    end = time.monotonic() + 10
    while True:
        try:
            return path.read_bytes()
        except FileNotFoundError:
            return b""
        except PermissionError:
            if time.monotonic() > end:
                raise
            time.sleep(0.1)


def test_data_that_an_earlier_stop_left_is_deleted(commands):
    (chrome.FOLDER / "Default").mkdir(parents=True)
    (chrome.FOLDER / "Default" / "Cookies").write_text("old", encoding="utf-8")

    with chrome.opened():
        assert not (chrome.FOLDER / "Default" / "Cookies").exists()

    assert not chrome.FOLDER.exists()
