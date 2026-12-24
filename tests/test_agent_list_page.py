"""The one list of step 2 on the screen (docs/adr/0013): the row, the title, the fold, the search, and what changes after the
window. agent_list.js has the tests. They run the scripts of index.html in Node, as test_auth_page.py does for step 3.
"""

import re
import subprocess
from pathlib import Path

import pytest

TESTS = Path(__file__).resolve().parent
STATIC = TESTS.parent / "shell" / "static"
LIST = (TESTS / "agent_list.js").read_text(encoding="utf-8").split("const tests = {")[1]
NAMES = re.findall(r"^  async (\w+)\(\)", LIST, re.MULTILINE)
STYLE = re.sub(r"/\*.*?\*/", "", (STATIC / "css" / "style.css").read_text(encoding="utf-8"), flags=re.DOTALL)


@pytest.mark.parametrize("name", NAMES)
def test_the_list(name):
    done = subprocess.run(["node", str(TESTS / "agent_list.js"), str(STATIC / "js"), name],
                          capture_output=True, encoding="utf-8", timeout=30)
    assert done.returncode == 0, done.stderr


def test_a_long_name_is_cut_in_one_line():
    [rule] = re.findall(r"^\.agents \.who\{([^}]*)\}", STYLE, re.MULTILINE)
    assert {"overflow:hidden", "text-overflow:ellipsis", "white-space:nowrap"} <= set(rule.replace("\n", "").replace(" ", "").split(";"))


def test_the_old_two_lists_are_gone():
    text = "".join(path.read_text(encoding="utf-8") for path in STATIC.rglob("*") if path.suffix in (".js", ".css", ".html"))
    assert "Space 裡其他的" not in text and "這個專案在用" not in text
