"""python -m hands_on browser: a clean Chrome that is signed in with the test account, for 「連結」 (VC-647).

These tests open the real Chrome without a window. The platform, its pages, the account and the password are fake."""

import json
import subprocess
import threading
from urllib.parse import urlsplit

import pytest
from test_hands_on import EMAIL, PASSWORD, Platform, save, target  # noqa: F401  (target is a fixture)

from hands_on import __main__ as hands_on
from hands_on import browser
from shell import server

FORM = '<form><input type="email"><input type="password"><button>登入</button></form>'
# Like a page of today: the script sends the words, and it then shows another page without a new address.
SCRIPT = """<script>
document.querySelector("form").addEventListener("submit", async event => {
  event.preventDefault();
  const [email, password] = [...document.querySelectorAll("input")].map(field => field.value);
  const answer = await fetch("/api/v1/auth/login", {method: "POST", body: JSON.stringify({email, password})});
  if (answer.ok) { document.cookie = "COOKIE"; document.body.innerHTML = `AFTER`; }
});
</script>"""


class WebPlatform(Platform):
    """The platform with its sign-in page. As on the real one, a cookie keeps the token, and the API reads only the header."""

    def __init__(self):
        super().__init__()
        self.form, self.after, self.cookie = FORM, "<header>${email}</header>", "access_token=web"
        self.me = EMAIL        # the account that the token is of
        self.move_to = None    # another address that the first page goes to
        self.seen = []         # each address that a browser asked for
        self.opened = threading.Event()

    def _handler(platform):
        class Handler(super()._handler()):
            def do_GET(self):
                if "Sec-Fetch-Mode" not in self.headers:   # VCStage, not a browser
                    return super().do_GET()
                platform.seen.append(self.path)
                platform.opened.set()
                if self.path == "/api/v1/users/me":
                    known = self.headers.get("Authorization") == "Bearer web"
                    return self.send_json({"email": platform.me} if known else {}, 200 if known else 401)
                if platform.move_to:
                    self.send_response(302)
                    self.send_header("Location", platform.move_to)
                    self.send_header("Content-Length", "0")
                    return self.end_headers()
                page = (platform.form + SCRIPT.replace("COOKIE", platform.cookie).replace("AFTER", platform.after)).encode()
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(page)))
                self.end_headers()
                self.wfile.write(page)

        return Handler


@pytest.fixture
def platform():
    platform = WebPlatform()
    yield platform
    platform.stop()


@pytest.fixture
def chrome(tmp_path, monkeypatch):
    """The commands that start Chrome. The person closes the window as soon as Chrome is signed in."""
    commands = []
    real = subprocess.Popen

    class Chrome(real):
        def __init__(self, command, **more):
            commands.append(command)
            super().__init__(command, **more)

        def wait(self, timeout=None):
            if self.poll() is None:
                self.kill()
            return super().wait(timeout)

    monkeypatch.setattr(server, "MOCK", False)
    monkeypatch.setattr(browser, "FOLDER", tmp_path / "chrome")
    monkeypatch.setattr(browser, "FLAGS", [*browser.FLAGS, "--headless=new"])
    monkeypatch.setattr(browser.subprocess, "Popen", Chrome)
    return commands


def test_chrome_opens_signed_in_and_leaves_nothing(target, platform, chrome, capsys):  # noqa: F811
    save(platform)

    hands_on.main(["browser"])

    out = "".join(capsys.readouterr())
    assert "登入的是測試帳號" in out and "登入資料也刪掉了" in out
    assert platform.logins == 2   # one of the program, for the check of the Spaces, and one of the browser
    assert not browser.FOLDER.exists()
    assert PASSWORD not in out + json.dumps(chrome, ensure_ascii=False) + "".join(platform.seen)
    assert f"--user-data-dir={browser.FOLDER}" in chrome[0]   # not the profile of Vans


def stops(platform, monkeypatch, words):
    """The command stops with these words, and it leaves no browser data."""
    save(platform)
    monkeypatch.setattr(browser, "WAIT", 3.0)
    with pytest.raises(SystemExit, match=words) as stop:
        hands_on.main(["browser"])
    assert PASSWORD not in str(stop.value)
    assert not browser.FOLDER.exists()


def test_an_account_with_another_space_opens_no_browser(target, platform, chrome, monkeypatch):  # noqa: F811
    platform.spaces = [*platform.spaces, {"id": 3, "name": "第 1 組"}]
    stops(platform, monkeypatch, "只能進「Vans測試」")
    assert chrome == []


@pytest.mark.parametrize("more", ['<input placeholder="邀請碼">', '<input type="password">'])
def test_a_page_that_asks_for_more_gets_no_password(target, platform, chrome, monkeypatch, more):  # noqa: F811
    platform.form = FORM.replace("<button>", more + "<button>")
    stops(platform, monkeypatch, "沒有輸入密碼")
    assert platform.logins == 1


def test_another_address_gets_no_password(target, platform, chrome, monkeypatch):  # noqa: F811
    other = WebPlatform()
    try:
        platform.move_to = f"http://127.0.0.1:{urlsplit(other.client().base).port}/"
        stops(platform, monkeypatch, "沒有輸入密碼")
        assert other.seen and other.logins == 0
    finally:
        other.stop()


@pytest.mark.parametrize("after, cookie, me, words", [
    ("<p>驗證碼寄到 ${email}</p><input>", "wait=yes", EMAIL, "可能要驗證碼"),   # it shows the Email, but it is not signed in yet
    ("<header>${email}</header>", "access_token=web", "somebody@example.com", "沒有說這是測試帳號"),
    (FORM, "access_token=web", EMAIL, "登入畫面還在"),
])
def test_it_stops_when_the_test_account_is_not_signed_in(target, platform, chrome, monkeypatch, after, cookie, me,  # noqa: F811
                                                         words):
    platform.after, platform.cookie, platform.me = after, cookie, me
    stops(platform, monkeypatch, words)
    assert platform.logins == 2   # it does not try again


def test_it_says_what_the_platform_answered(target, platform, chrome, monkeypatch):  # noqa: F811
    account = platform.refuse

    def only_the_program(method, path, body):
        answer = account(method, path, body)
        return (429, {"detail": "too many"}) if path.endswith("/login") and platform.logins == 2 else answer

    platform.refuse = only_the_program
    stops(platform, monkeypatch, "登入畫面還在（平台回答 429）")
    assert platform.logins == 2


def test_vcstage_opens_in_a_second_tab(target, platform, chrome, monkeypatch):  # noqa: F811
    save(platform)
    vcstage = WebPlatform()
    monkeypatch.setattr(hands_on, "print", lambda *_words, **_more: vcstage.opened.wait(10), raising=False)
    try:
        hands_on.main(["browser", "--port", str(urlsplit(vcstage.client().base).port)])
        assert "/" in vcstage.seen
    finally:
        vcstage.stop()


def test_data_that_an_earlier_stop_left_is_deleted(target, platform, chrome, monkeypatch):  # noqa: F811
    save(platform)
    (browser.FOLDER / "Default").mkdir(parents=True)
    (browser.FOLDER / "Default" / "Cookies").write_text("old", encoding="utf-8")

    hands_on.main(["browser"])

    assert not browser.FOLDER.exists()
