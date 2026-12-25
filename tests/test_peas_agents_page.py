"""The 確認視窗 for a PEAS agent on the screen (docs/adr/0014). peas_agents_page.js has the tests. They run the scripts of
the window in Node, as test_agent_page.py does. The list and the question of step 1 are in test_agent_source_page.py.
"""

import re
import subprocess
from pathlib import Path

import pytest

TESTS = Path(__file__).resolve().parent
STATIC = TESTS.parent / "shell" / "static"
LIST = (TESTS / "peas_agents_page.js").read_text(encoding="utf-8").split("const tests = {")[1]
NAMES = re.findall(r"^  async (\w+)\(\)", LIST, re.MULTILINE)


@pytest.mark.parametrize("name", NAMES)
def test_the_window_of_peas(name):
    done = subprocess.run(["node", str(TESTS / "peas_agents_page.js"), str(STATIC), name],
                          capture_output=True, encoding="utf-8", timeout=30)
    assert done.returncode == 0, done.stderr
