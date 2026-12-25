"""ai.call() and ai.stopCall() of stage/ai.js, the page side of 即時通話 (docs/adr/0016). call_page.js has the tests.
They run in Node with a fake browser: no real microphone, no sound and no window.
"""

import re
import subprocess
from pathlib import Path

import pytest

TESTS = Path(__file__).resolve().parent
AI_JS = TESTS.parent / "stage" / "ai.js"
LIST = (TESTS / "call_page.js").read_text(encoding="utf-8").split("const tests = {")[1]
NAMES = re.findall(r"^  async (\w+)\(\)", LIST, re.MULTILINE)


@pytest.mark.parametrize("name", NAMES)
def test_call(name):
    done = subprocess.run(["node", str(TESTS / "call_page.js"), str(AI_JS), name],
                          capture_output=True, encoding="utf-8", timeout=30)
    assert done.returncode == 0, done.stderr
