def pytest_configure(config):
    # pytest-xdist reads this mark. It is only in the workflow Tests (ci-packages.txt), and pytest must know the mark without it.
    config.addinivalue_line("markers", "xdist_group(name): one process runs all the tests with this name")
