import pytest
from state_goes_back import state_goes_back


def pytest_configure(config):
    # pytest-xdist reads this mark. It is only in the workflow Tests (ci-packages.txt), and pytest must know the mark without it.
    config.addinivalue_line("markers", "xdist_group(name): one process runs all the tests with this name")


@pytest.fixture(autouse=True)
def no_state_of_an_earlier_test():
    """It starts before the other fixtures of one test and ends after them. A fixture of a whole module starts earlier."""
    with state_goes_back():
        yield
