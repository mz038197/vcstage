"""連結 and 撤銷 of vans-mcp (docs/adr/0014): the student gives VCStage a 課堂金鑰 with the invite code of the teacher.
Only the HTTP entries of VCStage are used: the stage, and the port of the 確認視窗 for the return. The router is a fake one.
"""

import json
import subprocess
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit

import pytest
import requests
from clients import another_computer, this_computer
from fake_router import KEY, router  # noqa: F401 (router is a fixture)
from fake_router_oauth import DESCRIPTION, LINKED_KEY
from window_project import folder  # noqa: F401 (a fixture)

from shell import router_link, server

REPO = Path(__file__).resolve().parent.parent
FROM_ROUTER = {"Sec-Fetch-Site": "cross-site", "Sec-Fetch-Mode": "navigate", "Sec-Fetch-Dest": "document"}


class Student:
    def __init__(self, root, window, oauth):
        self.root, self.window, self.oauth = root, window, oauth
        self.said, self.pages = [], []   # each answer with its address and headers, and only the bodies

    def heard(self, answer):
        self.said.append(f"{answer.url} {answer.headers} {answer.text}")
        self.pages.append(answer.text)
        return answer

    def press(self):
        return self.heard(this_computer().post("/api/router-link/start"))

    def link(self):
        """連結 was pressed: the address of the page of the router."""
        answer = self.press()
        assert answer.status_code == 200, answer.text
        return answer.json()["url"]

    def comes_back(self, url, method="GET", **headers):
        return self.heard(requests.request(method, url, headers={**FROM_ROUTER, **headers}, timeout=15, allow_redirects=False))

    def links(self):
        answer = self.comes_back(self.oauth.browser_agrees(self.link()))
        assert answer.status_code == 200, answer.text

    def state(self):
        return self.heard(this_computer().get("/api/router-link")).json()["state"]

    def revoke(self):
        return self.heard(this_computer().post("/api/router-link/revoke"))

    def key(self):
        return router_link.linked_key(self.root).key


@pytest.fixture
def student(folder, router, monkeypatch):  # noqa: F811
    (folder / "agent-source.json").write_text('{"source": "peas"}', encoding="utf-8")
    monkeypatch.setattr(server.STATE, "router_link", router_link.RouterLink())
    monkeypatch.setattr(server.STATE, "router_link_problem", "")
    window = server.start_agent_window(8790)
    student = Student(folder, window, router.oauth)
    yield student
    student.window.stop()


def changed(url, **new):
    """The same address with other values. None takes a name out."""
    values = {**dict(parse_qsl(urlsplit(url).query)), **new}
    return f"{url.split('?')[0]}?" + urlencode({name: value for name, value in values.items() if value is not None})


# --- the way of the student


def test_the_student_links_and_gets_the_key(student):
    assert student.state() == "none"
    page = student.link()
    asked = dict(parse_qsl(urlsplit(page).query))
    assert asked["redirect_uri"].startswith(f"http://127.0.0.1:{student.window.number}/")
    assert (asked["scope"], asked["code_challenge_method"]) == ("student key", "S256")
    answer = student.comes_back(student.oauth.browser_agrees(page))
    assert answer.status_code == 200 and "可以關掉這個分頁" in answer.text
    assert (student.state(), student.key()) == ("ok", LINKED_KEY)


def test_vcstage_registers_as_a_public_program_on_this_computer(student):
    page = student.link()
    [asked] = student.oauth.registered
    assert (asked["client_name"], asked["token_endpoint_auth_method"], asked["scope"]) == ("VCStage", "none", "student key")
    assert asked["redirect_uris"] == [dict(parse_qsl(urlsplit(page).query))["redirect_uri"]]


def test_after_a_closed_tab_the_student_presses_again(student):
    student.link()
    student.links()
    assert student.state() == "ok"


def test_a_student_who_does_not_agree_reads_it_and_can_press_again(student):
    answer = student.comes_back(student.oauth.browser_refuses(student.link()))
    assert answer.status_code == 400 and "你沒有同意" in answer.text
    assert student.state() == "none"
    student.links()
    assert student.state() == "ok"


def test_each_tab_hears_of_the_key(student, monkeypatch):
    before = server.check_project_files()
    student.links()
    linked = server.check_project_files()
    assert linked > before == server.check_project_files() - 1
    student.oauth.usable = False
    student.state()
    assert server.check_project_files() > linked


# --- only the return of the newest 連結, one time


def refused(student, url, **headers):
    answer = student.comes_back(url, **headers)
    assert answer.status_code in (400, 403), answer.text
    assert student.key() is None and student.oauth.exchanged == []


@pytest.mark.parametrize("new", [{"state": "x" * 43}, {"state": None}, {"state": ""}, {"state": "狀態"},
                                 {"iss": "https://other.example.com"}, {"iss": None}], ids=str)
def test_a_return_that_is_not_of_this_link_is_refused_and_the_right_one_works(student, new):
    right = student.oauth.browser_agrees(student.link())
    refused(student, changed(right, **new))
    assert student.comes_back(right).status_code == 200 and student.key() == LINKED_KEY


def test_a_return_with_a_name_two_times_is_refused(student):
    right = student.oauth.browser_agrees(student.link())
    refused(student, right + "&state=" + "x" * 43)
    refused(student, right + "&code=other")
    assert student.comes_back(right).status_code == 200


def test_a_return_with_no_link_is_refused(student):
    refused(student, f"{student.window.url}link/return?code=x&state=&iss={student.oauth.issuer}")
    refused(student, f"{student.window.url}link/return")


def test_an_old_return_is_refused(student, monkeypatch):
    now = router_link.time.monotonic()
    right = student.oauth.browser_agrees(student.link(), seconds=9999)
    clock = type("Clock", (), {"monotonic": staticmethod(lambda: now + 16 * 60), "time": staticmethod(router_link.time.time)})
    with monkeypatch.context() as later:
        later.setattr(router_link, "time", clock)
        refused(student, right)
    clock = type("Clock", (), {"monotonic": staticmethod(lambda: now + 14 * 60), "time": staticmethod(router_link.time.time)})
    with monkeypatch.context() as later:
        later.setattr(router_link, "time", clock)
        assert student.comes_back(right).status_code == 200


def test_a_return_works_only_one_time(student):
    right = student.oauth.browser_agrees(student.link())
    assert student.comes_back(right).status_code == 200
    again = student.comes_back(right)
    assert again.status_code == 400 and "已經用過" in again.text
    assert len(student.oauth.exchanged) == 1 and student.key() == LINKED_KEY
    student.revoke()
    assert student.comes_back(right).status_code == 400 and student.key() is None


def test_a_return_with_an_error_uses_up_the_link(student):
    page = student.link()
    student.comes_back(student.oauth.browser_refuses(page))
    refused(student, student.oauth.browser_agrees(page))


def test_only_the_newest_of_two_links_counts(student):
    first, second = student.link(), student.link()
    old, new = student.oauth.browser_agrees(first), student.oauth.browser_agrees(second)
    refused(student, old)
    refused(student, changed(old, code=dict(parse_qsl(urlsplit(new).query))["code"]))
    assert student.comes_back(new).status_code == 200 and student.key() == LINKED_KEY
    assert student.comes_back(old).status_code == 400


@pytest.mark.parametrize("what", ["revoke", "press"])
def test_a_link_that_the_student_left_during_the_exchange_brings_no_key(student, what):
    right = student.oauth.browser_agrees(student.link())
    student.oauth.during_exchange = lambda: getattr(student, what)()
    assert student.comes_back(right).status_code == 400
    assert student.key() is None and student.state() == "none"


# --- who can come in


@pytest.mark.parametrize("host", ["evil.example.com", "evil.example.com:{port}", "127.0.0.1", "127.0.0.1:1", "192.168.1.20:{port}"])
def test_a_return_with_a_wrong_host_is_refused(student, host):
    right = student.oauth.browser_agrees(student.link())
    refused(student, right, Host=host.format(port=student.window.number))
    assert student.comes_back(right, Host=f"localhost:{student.window.number}").status_code == 200


@pytest.mark.parametrize("method", ["POST", "PUT", "HEAD", "OPTIONS"])
def test_only_a_get_can_return(student, method):
    right = student.oauth.browser_agrees(student.link())
    assert student.comes_back(right, method=method).status_code == 403
    assert student.key() is None
    assert student.comes_back(right).status_code == 200


@pytest.mark.parametrize("path", ["window/work", "link", "link/return/", "link/other", "static/css/style.css", "command/list"])
def test_another_site_gets_nothing_else_of_the_window(student, path):
    assert student.comes_back(student.window.url + path).status_code == 403
    own = requests.get(student.window.url + "window/work", headers={"Sec-Fetch-Site": "same-origin"}, timeout=15)
    assert own.status_code == 200


def test_another_site_posts_nothing_to_the_window(student):
    for path in ("window/plan", "window/answer", "link/return"):
        answer = student.comes_back(student.window.url + path, method="POST", Origin=student.oauth.issuer)
        assert answer.status_code == 403


def test_only_this_computer_links_and_revokes(student):
    student.links()
    for method, path in (("GET", ""), ("POST", "/start"), ("POST", "/revoke")):
        assert another_computer().request(method, f"/api/router-link{path}").status_code == 403
        other_site = this_computer(origin="https://evil.example.com").request(method, f"/api/router-link{path}")
        assert other_site.status_code == 403
    assert student.key() == LINKED_KEY
    assert student.revoke().status_code == 200


# --- a key that stops


def test_the_key_ends_with_the_class_session(student, monkeypatch):
    student.oauth.expires_in = 100
    student.links()
    now = router_link.time.time()
    monkeypatch.setattr(router_link.time, "time", lambda: now + 90)
    assert student.key() == LINKED_KEY
    monkeypatch.setattr(router_link.time, "time", lambda: now + 101)
    linked = router_link.linked_key(student.root)
    assert (linked.state, linked.key, student.state()) == ("expired", None, "expired")
    assert "第 3 步" in linked.problem and "連結" in linked.problem


def test_the_light_changes_when_the_router_refuses_the_key(student):
    student.links()
    student.oauth.usable = False
    assert (student.state(), student.key()) == ("expired", None)
    assert LINKED_KEY not in (student.root / ".vcstage" / "router-link.json").read_text(encoding="utf-8")
    student.oauth.usable = True
    assert student.state() == "expired"   # only a new 連結
    student.links()
    assert student.state() == "ok"


@pytest.mark.parametrize("broken", [(500, {}), (403, {}), (302, {}), (429, {})], ids=lambda broken: str(broken[0]))
def test_a_router_that_cannot_answer_does_not_end_the_key(student, broken):
    student.links()
    student.oauth.broken = broken
    assert (student.state(), student.key()) == ("unknown", LINKED_KEY)
    student.oauth.broken = None
    assert student.state() == "ok"


def test_a_401_of_somebody_else_ends_only_that_key(student):
    student.links()
    router_link.key_refused(student.root, "an-older-key")
    assert student.key() == LINKED_KEY
    router_link.key_refused(student.root, LINKED_KEY)
    assert router_link.linked_key(student.root).state == "expired"


@pytest.mark.parametrize("text", ["{", "[]", "{}", '{"key": 5, "ends_at": 9e12}', '{"key": "a\\nb", "ends_at": 9e12}',
                                  '{"key": "a", "ends_at": true}', '{"key": "a", "ends_at": NaN}'])
def test_a_broken_file_gives_no_key(student, text):
    file = student.root / ".vcstage" / "router-link.json"
    file.write_text(text, encoding="utf-8")
    assert student.key() is None and student.state() in ("none", "expired")
    student.links()
    assert student.state() == "ok"


# --- 撤銷


def test_revoke_deletes_the_key_on_this_computer(student):
    student.links()
    asked = len(student.oauth.exchanged), len(student.oauth.registered)
    assert student.revoke().status_code == 200
    assert (student.state(), student.key()) == ("none", None)
    assert LINKED_KEY not in all_files(student.root)
    assert asked == (len(student.oauth.exchanged), len(student.oauth.registered))   # the router cannot end a key
    assert student.revoke().status_code == 200   # another tab did it already


def test_revoke_also_ends_a_link_that_is_half_done(student):
    right = student.oauth.browser_agrees(student.link())
    student.revoke()
    refused(student, right)


# --- the router says no


@pytest.mark.parametrize("broken", [(400, {"error": "invalid_client_metadata", "error_description": DESCRIPTION}), (500, {}),
                                    (302, {}), (201, []), (201, {"client_id": 5}), (200, {"client_id": "rc_x"})], ids=str)
def test_a_registration_that_does_not_work_says_so(student, broken):
    student.oauth.broken = broken
    answer = student.press()
    assert answer.status_code == 409 and "連結" in answer.json()["error"]
    student.oauth.broken = None
    student.links()


def test_no_network_says_so(student, router, monkeypatch):  # noqa: F811
    monkeypatch.setattr(router_link, "ROUTER_SECONDS", 0.3)
    router.may_answer.clear()
    answer = student.press()
    assert (answer.status_code, answer.json()["code"]) == (409, "network")
    router.may_answer.set()


@pytest.mark.parametrize("broken", [
    (400, {"error": "invalid_grant", "error_description": DESCRIPTION}), (401, {"error": "invalid_client"}), (500, {}), (302, {}),
    (200, []), (200, {"access_token": LINKED_KEY}),
    (200, {"access_token": LINKED_KEY, "expires_in": True, "scope": "student key"}),
    (200, {"access_token": f"{LINKED_KEY}\n", "expires_in": 60, "scope": "student key"}),
    (200, {"access_token": LINKED_KEY, "expires_in": 60, "scope": "openid student"})], ids=str)
def test_an_exchange_that_does_not_work_keeps_nothing(student, broken):
    right = student.oauth.browser_agrees(student.link())
    student.oauth.broken = broken
    answer = student.comes_back(right)
    assert answer.status_code == 400 and "再按一次" in answer.text
    student.oauth.broken = None
    assert student.key() is None and LINKED_KEY not in all_files(student.root)


@pytest.mark.parametrize("why", ["old code", "class ended"])
def test_the_router_gives_no_key(student, why):
    page = student.link()
    right = student.oauth.browser_agrees(page, seconds=0 if why == "old code" else 60)
    student.oauth.usable = why == "old code"
    answer = student.comes_back(right)
    assert answer.status_code == 400 and "router 沒有給金鑰" in answer.text and student.key() is None


# --- the key stays inside


def all_files(root):
    return "\n".join(path.read_bytes().decode("utf-8", "replace") for path in root.rglob("*")
                     if path.is_file() and path.name != "agent.lock")   # locked


def test_nobody_sees_the_key_and_git_does_not_take_it(student, capfd, caplog):
    caplog.set_level("DEBUG")
    subprocess.run(["git", "init", "-q", student.root], check=True)
    (student.root / ".gitignore").write_bytes((REPO / ".gitignore").read_bytes())
    student.links()
    student.comes_back(student.oauth.browser_refuses(student.link()))
    student.oauth.broken = (500, {"error": LINKED_KEY})
    student.press()
    student.state()
    student.oauth.broken = None
    linked = router_link.linked_key(student.root)
    student.said += [repr(linked), str(this_computer().get("/api/status").text), *capfd.readouterr(), caplog.text]
    student.oauth.usable = False
    student.state()
    student.said += [repr(router_link.linked_key(student.root)), *capfd.readouterr(), caplog.text]
    student.oauth.usable = True
    student.links()
    said = "\n".join(student.said)
    for secret in (LINKED_KEY, "fake-refresh-token"):
        assert secret not in said, secret
    assert DESCRIPTION not in "\n".join(student.pages)
    listed = subprocess.run(["git", "-C", student.root, "ls-files", "-co", "--exclude-standard", "-z"], check=True,
                            capture_output=True).stdout.decode().split("\0")
    taken = [student.root / name for name in listed if name]
    assert student.root / "agent-source.json" in taken
    assert not any(LINKED_KEY in path.read_text(encoding="utf-8") for path in taken)
    assert student.key() == LINKED_KEY and "fake-refresh-token" not in all_files(student.root)


def test_the_return_page_keeps_its_address_for_itself(student):
    answer = student.comes_back(student.oauth.browser_agrees(student.link()))
    assert answer.headers["Referrer-Policy"] == "no-referrer" and answer.headers["Cache-Control"] == "no-store"
    assert "<script" not in answer.text


# --- where 連結 is


def test_a_key_in_env_is_not_a_link(student):
    assert KEY in server.ENV_FILE.read_text(encoding="utf-8")
    linked = router_link.linked_key(student.root)
    assert (student.state(), linked.state, linked.key) == ("none", "none", None)
    assert "還沒連結" in linked.problem and student.oauth.checked == 0


def test_a_second_vcstage_sends_the_student_to_the_first_one(student):
    first = student.window
    assert server.start_agent_window(8791) is None
    closed = this_computer().get("/api/router-link").json()["closed"]
    assert "另一個 VCStage" in closed and "先開的那一個按「連結」" in closed
    answer = student.press()
    assert (answer.status_code, answer.json()["error"]) == (409, closed)
    assert student.oauth.registered == []
    first.stop()
    student.window = server.start_agent_window(8791)
    assert this_computer().get("/api/router-link").json()["closed"] == ""
    student.links()


def test_agent_builder_has_no_link(student):
    (student.root / "agent-source.json").unlink()
    assert "router_link" not in this_computer().get("/api/status").json()["source"]["features"]
    assert student.press().status_code == 409 and student.oauth.registered == []
    (student.root / "agent-source.json").write_text(json.dumps({"source": "peas"}), encoding="utf-8")
    assert "router_link" in this_computer().get("/api/status").json()["source"]["features"]
    assert student.press().status_code == 200


def test_the_mock_mode_asks_no_router(student, monkeypatch):
    monkeypatch.setattr(server, "MOCK", True)
    assert student.press().status_code == 409
    assert student.state() == "none" and student.oauth.registered == [] and student.oauth.checked == 0
