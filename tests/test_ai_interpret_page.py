"""ai.interpret() and ai.stopInterpreting() of stage/ai.js, the page side of 即時口譯 (VC-600). interpret_page.js has the
tests. They run in Node with a fake browser, as test_ai_captions_page.py: no real microphone, no speaker and no window.
"""

import re
import subprocess
from pathlib import Path

import pytest

TESTS = Path(__file__).resolve().parent
AI_JS = TESTS.parent / "stage" / "ai.js"
LIST = (TESTS / "interpret_page.js").read_text(encoding="utf-8").split("const tests = {")[1]
NAMES = re.findall(r"^  async (\w+)\(\)", LIST, re.MULTILINE)


@pytest.mark.parametrize("name", NAMES)
def test_interpret(name):
    done = subprocess.run(["node", str(TESTS / "interpret_page.js"), str(AI_JS), name],
                          capture_output=True, encoding="utf-8", timeout=30)
    assert done.returncode == 0, done.stderr
