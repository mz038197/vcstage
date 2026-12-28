import sys

import pytest
from nothing_left import clean, remember, snapshot, wait_and_find
from state_goes_back import state_goes_back


def pytest_configure(config):
    # pytest-xdist reads this mark. It is only in the workflow Tests (ci-packages.txt), and pytest must know the mark without it.
    config.addinivalue_line("markers", "xdist_group(name): one process runs all the tests with this name")


@pytest.hookimpl(tryfirst=True)
def pytest_runtest_setup(item):
    """Before the fixtures of this test: keep the shared settings and the threads."""
    item.nothing_left_saved = snapshot()


@pytest.hookimpl(hookwrapper=True, tryfirst=True)
def pytest_runtest_teardown(item, nextitem):
    """Keep a reply that is still open, let the fixtures finish, then fail this test if it left something."""
    remember()
    yield
    saved = getattr(item, "nothing_left_saved", None)
    if saved is None:
        return
    found = wait_and_find(saved)
    clean(saved)
    item.nothing_left_found = found


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    """A leftover fails this test. The failure of the test itself stays."""
    outcome = yield
    report = outcome.get_result()
    found = getattr(item, "nothing_left_found", None)
    if call.when == "teardown" and found:
        report.outcome = "failed"
        report.longrepr = "這個測試留下了：" + "；".join(found)


@pytest.fixture(autouse=True)
def no_state_of_an_earlier_test():
    """It starts before the other fixtures of one test and ends after them. A fixture of a whole module starts earlier."""
    with state_goes_back():
        yield


@pytest.fixture(autouse=True)
def no_real_folder_or_hint(tmp_path, no_state_of_an_earlier_test):
    """Each test uses a temporary folder, a temporary .env, a temporary agents.json, and a new hint.
    A test that needs the real ROOT sets it back.

    It does not use monkeypatch: that fixture must start after the STATE of an earlier test goes back."""
    server = sys.modules.get("shell.server")   # a test that does not use VCStage does not wait for its import
    if not server:
        yield
        return
    before = server.ROOT, server.ENV_FILE, server.AGENTS_FILE, server.PAGE_HINT
    server.ROOT, server.ENV_FILE = tmp_path, tmp_path / ".env"
    server.AGENTS_FILE, server.PAGE_HINT = tmp_path / "agents.json", server.page_hint.PageHint()
    try:
        yield
    finally:
        server.ROOT, server.ENV_FILE, server.AGENTS_FILE, server.PAGE_HINT = before
