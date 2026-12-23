"""The fields of the 確認視窗 on the screen (VC-506): 修改 has no tools, and 看差別並更新 only while the first tools wait.
agent_form.js has the tests. They run the files of shell/static/agent-window/ in Node, as test_auth_page.py does for step 3.
"""

import re
import subprocess
from pathlib import Path

import pytest

TESTS = Path(__file__).resolve().parent
SCRIPTS = TESTS.parent / "shell" / "static" / "agent-window"
LIST = (TESTS / "agent_form.js").read_text(encoding="utf-8").split("const tests = {")[1]
NAMES = re.findall(r"^  (\w+)\(\) \{", LIST, re.MULTILINE)


@pytest.mark.parametrize("name", NAMES)
def test_the_form(name):
    done = subprocess.run(["node", str(TESTS / "agent_form.js"), str(SCRIPTS), name],
                          capture_output=True, encoding="utf-8", timeout=30)
    assert done.returncode == 0, done.stderr
