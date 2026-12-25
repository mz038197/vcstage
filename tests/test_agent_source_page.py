"""The agent 來源 on the screen (docs/adr/0014): the choice in step 1, the steps of PEAS, and the chats that follow.
agent_source_page.js has the tests. They run the scripts of index.html in Node, as test_agent_list_page.py does.
"""

import re
import subprocess
from pathlib import Path

import pytest

TESTS = Path(__file__).resolve().parent
SCRIPTS = TESTS.parent / "shell" / "static" / "js"
LIST = (TESTS / "agent_source_page.js").read_text(encoding="utf-8").split("const tests = {")[1]
NAMES = re.findall(r"^  async (\w+)\(\)", LIST, re.MULTILINE)


@pytest.mark.parametrize("name", NAMES)
def test_the_source(name):
    done = subprocess.run(["node", str(TESTS / "agent_source_page.js"), str(SCRIPTS), name],
                          capture_output=True, encoding="utf-8", timeout=30)
    assert done.returncode == 0, done.stderr
