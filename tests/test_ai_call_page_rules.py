"""The rules of 即時通話 on the page (docs/adr/0016): the words of both sides, the reason of each end, one microphone, and no
朗讀 during a call. call_rules_page.js has the tests. They run stage/ai.js in Node with a fake browser, as test_ai_call_page.py.
"""

import re
import subprocess
from pathlib import Path

import pytest

TESTS = Path(__file__).resolve().parent
AI_JS = TESTS.parent / "stage" / "ai.js"
LIST = (TESTS / "call_rules_page.js").read_text(encoding="utf-8").split("const tests = {")[1]
NAMES = re.findall(r"^  async (\w+)\(\)", LIST, re.MULTILINE)


@pytest.mark.parametrize("name", NAMES)
def test_call(name):
    done = subprocess.run(["node", str(TESTS / "call_rules_page.js"), str(AI_JS), name],
                          capture_output=True, encoding="utf-8", timeout=30)
    assert done.returncode == 0, done.stderr
