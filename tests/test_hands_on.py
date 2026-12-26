"""python -m hands_on: VCStage signs in by itself with the test account, only for the hands-on test (VC-647).

Every account and password here is fake. The tests write to the real Windows Credential Manager under a name of their
own, and they delete it again."""

import os
import subprocess
import uuid
from pathlib import Path

import pytest
from fake_platform import FakePlatform

from hands_on import __main__ as hands_on
from hands_on import credential
from publish import template
from shell import server

REPO = Path(__file__).resolve().parent.parent
EMAIL, PASSWORD = "tester@example.com", "fake 密碼 only-for-tests"


@pytest.fixture
def target(monkeypatch):
    name = f"VCStage pytest {uuid.uuid4()}"
    monkeypatch.setattr(credential, "TARGET", name)
    yield name
    credential.delete()


class Platform(FakePlatform):
    """A platform with one account. spaces: what this account can enter."""

    def __init__(self):
        super().__init__()
        self.spaces = [{"id": 2, "name": "Vans測試"}]
        self.total = None   # how many Spaces the platform says there are, when it says a number
        self.logins = 0
        self.refuse = self.account

    def account(self, method, path, body):
        if path == "/api/v1/auth/login":
            self.logins += 1
            if body != {"email": EMAIL, "password": PASSWORD}:
                return 401, {"detail": f"wrong password {body['password']}"}
            return 200, {"access_token": "token", "user_id": "7"}
        total = {} if self.total is None else {"total": self.total}
        return (200, {"spaces": self.spaces, **total}) if path == "/api/v1/spaces" else None


@pytest.fixture
def platform():
    platform = Platform()
    yield platform
    platform.stop()


@pytest.fixture
def opened(tmp_path, monkeypatch):
    """The words of each start of VCStage. The start itself is replaced: it runs until Ctrl+C."""
    starts = []
    monkeypatch.setattr(server, "STATE", server.State())
    monkeypatch.setattr(server, "MOCK", False)
    monkeypatch.setattr(server, "ENV_FILE", tmp_path / ".env")
    monkeypatch.setattr(server, "AGENTS_FILE", tmp_path / "agents.json")
    for name in ("MITAC_BASE_URL", "MITAC_EMAIL"):
        monkeypatch.setenv(name, "of the student")
    monkeypatch.setattr(hands_on.sys, "argv", ["hands_on"])
    monkeypatch.setattr(server, "main", lambda: starts.append(hands_on.sys.argv[1:]))
    return starts


def save(platform, password=PASSWORD):
    credential.save(credential.Account(platform.client().base, EMAIL, password))


def test_the_credential_manager_gives_back_what_was_saved(target):
    assert credential.read() is None

    credential.save(credential.Account("http://127.0.0.1:1", EMAIL, PASSWORD))
    credential.save(credential.Account("http://127.0.0.1:2", EMAIL, PASSWORD))   # a new password goes over the old one

    assert credential.read() == credential.Account("http://127.0.0.1:2", EMAIL, PASSWORD)


def test_the_text_of_an_account_does_not_show_the_password():
    assert PASSWORD not in repr(credential.Account("http://127.0.0.1:1", EMAIL, PASSWORD))


def test_vcstage_opens_and_is_signed_in(target, platform, opened, tmp_path, capsys):
    save(platform)

    hands_on.main(["--port", "8899"])

    assert opened == [["--no-browser", "--port", "8899"]]
    status = server.AGENT_BUILDER.status()
    assert (status["logged_in"], status["email"], status["base_url"]) == (True, EMAIL, platform.client().base)
    assert not (tmp_path / ".env").exists()   # the sign-in writes no account there: it can hold another one
    assert PASSWORD not in "".join(capsys.readouterr())
    assert PASSWORD not in os.environ.values()


@pytest.mark.parametrize("spaces", [
    [{"id": 2, "name": "Vans測試"}, {"id": 3, "name": "第 1 組"}],
    [{"id": 3, "name": "第 1 組"}],
    [{"id": 2, "name": "Vans測試"}, {"id": 4, "name": "Vans測試"}],
    [],
])
def test_an_account_with_other_spaces_does_not_open_vcstage(target, platform, opened, spaces):
    save(platform)
    platform.spaces = spaces

    with pytest.raises(SystemExit) as stop:
        hands_on.main([])

    assert "只能進「Vans測試」" in str(stop.value)
    assert all(space["name"] in str(stop.value) for space in spaces)
    assert opened == [] and server.STATE.client is None


def test_a_space_that_the_list_does_not_show_also_stops_it(target, platform, opened):
    save(platform)
    platform.total = 2

    with pytest.raises(SystemExit, match="只能進「Vans測試」"):
        hands_on.main([])
    assert opened == [] and server.STATE.client is None


def test_a_wrong_password_is_tried_only_once_and_is_not_shown(target, platform, opened, capsys):
    save(platform, "old fake password")

    with pytest.raises(SystemExit) as stop:
        hands_on.main([])

    assert "帳號或密碼錯誤" in str(stop.value)
    assert "old fake password" not in str(stop.value) + "".join(capsys.readouterr())
    assert platform.logins == 1 and opened == []


def test_without_a_saved_account_it_says_what_vans_does(target, opened):
    with pytest.raises(SystemExit, match="python -m hands_on save"):
        hands_on.main([])
    assert opened == []


def test_mock_mode_does_not_use_the_test_account(target, platform, opened, monkeypatch):
    save(platform)
    monkeypatch.setattr(server, "MOCK", True)

    with pytest.raises(SystemExit, match="MITAC_MOCK"):
        hands_on.main([])
    assert platform.logins == 0 and opened == []


def answers(monkeypatch, address, email, password):
    lines = iter([address, email])
    monkeypatch.setattr("builtins.input", lambda _question: next(lines))
    monkeypatch.setattr(hands_on.getpass, "getpass", lambda _question: password)


def test_save_asks_for_the_account_and_does_not_show_the_password(target, monkeypatch, capsys):
    answers(monkeypatch, " http://127.0.0.1:1/ ", f" {EMAIL} ", PASSWORD)

    hands_on.main(["save"])

    assert credential.read() == credential.Account("http://127.0.0.1:1", EMAIL, PASSWORD)
    assert PASSWORD not in "".join(capsys.readouterr())


@pytest.mark.parametrize("address, email, password", [
    ("127.0.0.1", EMAIL, PASSWORD), ("http://127.0.0.1:1", "", PASSWORD), ("http://127.0.0.1:1", EMAIL, "")])
def test_save_keeps_nothing_when_an_answer_is_missing(target, monkeypatch, address, email, password):
    answers(monkeypatch, address, email, password)

    with pytest.raises(SystemExit):
        hands_on.main(["save"])
    assert credential.read() is None


@pytest.mark.parametrize("words", [["save", PASSWORD], [PASSWORD], ["--port", PASSWORD]])
def test_a_password_in_the_command_is_refused_and_not_shown(target, capsys, words):
    with pytest.raises(SystemExit) as stop:
        hands_on.main(words)
    assert PASSWORD not in str(stop.value) + "".join(capsys.readouterr())
    assert credential.read() is None


def test_students_do_not_get_it():
    rules = template.rules_in((REPO / template.LIST).read_text(encoding="utf-8"))
    files = subprocess.run(["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"], cwd=REPO,
                           capture_output=True, check=True).stdout.decode("utf-8").split("\0")
    published = [path for path in files if path and template.is_listed(path, rules)]

    assert "hands_on/credential.py" in files and "shell/server.py" in published
    assert not [path for path in published if path.startswith("hands_on/")]
    # the AGENTS.md of the student comes from another file
    texts = [path for path in [*published, template.STUDENT_AGENTS] if (REPO / path).is_file()]
    assert not [path for path in texts if b"hands_on" in (REPO / path).read_bytes()]
