"""Stop a 朗讀 while it plays, and while VCStage still prepares the sound (VC-484). speech_page.js has the tests.

They run stage/ai.js in Node. GitHub's Windows runner has Node.
"""

import re
import subprocess
from pathlib import Path

import pytest

TESTS = Path(__file__).resolve().parent
AI_JS = TESTS.parent / "stage" / "ai.js"
LIST = (TESTS / "speech_page.js").read_text(encoding="utf-8").split("const tests = {")[1]
NAMES = re.findall(r"^  async (\w+)\(\)", LIST, re.MULTILINE)


@pytest.mark.parametrize("name", NAMES)
def test_stop(name):
    done = subprocess.run(["node", str(TESTS / "speech_page.js"), str(AI_JS), name],
                          capture_output=True, encoding="utf-8", timeout=30)
    assert done.returncode == 0, done.stderr
