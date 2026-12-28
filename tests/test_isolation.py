"""Each test uses a temporary folder, a fake .env, and a new hint (VC-621)."""

from pathlib import Path

from shell import server
from shell.page_hint import Need

REPO = Path(__file__).resolve().parent.parent
FAKE_ENV = "MITAC_EMAIL=fake-vc621@example.com\n"


def test_each_test_uses_the_isolation(request):
    assert "no_real_folder_or_hint" in request.fixturenames


def test_root_is_the_temporary_folder_of_this_test(tmp_path):
    assert server.ROOT.resolve() == tmp_path.resolve()
    assert server.ROOT.resolve() != REPO.resolve()


def test_env_file_is_a_fake_file_in_the_temporary_folder(tmp_path):
    assert server.ENV_FILE.resolve() == (tmp_path / ".env").resolve()
    assert server.ENV_FILE.resolve() != (REPO / ".env").resolve()
    server.ENV_FILE.write_text(FAKE_ENV, encoding="utf-8")
    assert server.ENV_FILE.read_text(encoding="utf-8") == FAKE_ENV


def test_agents_file_is_in_the_temporary_folder_of_this_test(tmp_path):
    assert server.AGENTS_FILE.resolve() == (tmp_path / "agents.json").resolve()
    assert server.AGENTS_FILE.resolve() != (REPO / "agents.json").resolve()
    assert server.AGENTS_FILE.parent.resolve() != REPO.resolve()


def test_this_test_leaves_a_hint():
    server.PAGE_HINT.show(Need("海盜店長"))
    assert server.PAGE_HINT.now()[1].name == "海盜店長"


def test_the_hint_of_the_earlier_test_is_gone():
    assert server.PAGE_HINT.now()[1] is None
