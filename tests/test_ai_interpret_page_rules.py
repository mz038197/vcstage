"""The rules of 即時口譯 on the page (VC-600): the reason of each end, one microphone, and no 朗讀 during it.
interpret_rules_page.js has the tests. They run stage/ai.js in Node with a fake browser, as test_ai_interpret_page.py.
"""

import re
import subprocess
from pathlib import Path

import pytest

TESTS = Path(__file__).resolve().parent
AI_JS = TESTS.parent / "stage" / "ai.js"
LIST = (TESTS / "interpret_rules_page.js").read_text(encoding="utf-8").split("const tests = {")[1]
NAMES = re.findall(r"^  async (\w+)\(\)", LIST, re.MULTILINE)


@pytest.mark.parametrize("name", NAMES)
def test_interpret(name):
    done = subprocess.run(["node", str(TESTS / "interpret_rules_page.js"), str(AI_JS), name],
                          capture_output=True, encoding="utf-8", timeout=30)
    assert done.returncode == 0, done.stderr
