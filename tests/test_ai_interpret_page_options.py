"""The options of ai.interpret() in stage/ai.js (VC-600): the language, the sound and the original words. VCStage checks them:
test_ai_interpret_languages.py. interpret_options_page.js has the tests. They run in Node, as test_ai_interpret_page.py.
"""

import re
import subprocess
from pathlib import Path

import pytest

TESTS = Path(__file__).resolve().parent
AI_JS = TESTS.parent / "stage" / "ai.js"
LIST = (TESTS / "interpret_options_page.js").read_text(encoding="utf-8").split("const tests = {")[1]
NAMES = re.findall(r"^  async (\w+)\(\)", LIST, re.MULTILINE)


@pytest.mark.parametrize("name", NAMES)
def test_options(name):
    done = subprocess.run(["node", str(TESTS / "interpret_options_page.js"), str(AI_JS), name],
                          capture_output=True, encoding="utf-8", timeout=30)
    assert done.returncode == 0, done.stderr
