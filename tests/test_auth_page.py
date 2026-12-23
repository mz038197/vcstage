"""Step 3 of the 連線設定 on the screen (VC-498): the light, the buttons, 連結 on a red row, and the check when the student comes
back. auth_page.js has the tests. They run shell/static/js/settings.js in Node. GitHub's Windows runner has Node.
"""

import re
import subprocess
from pathlib import Path

import pytest

TESTS = Path(__file__).resolve().parent
SCRIPTS = TESTS.parent / "shell" / "static" / "js"
LIST = (TESTS / "auth_page.js").read_text(encoding="utf-8").split("const tests = {")[1]
NAMES = re.findall(r"^  async (\w+)\(\)", LIST, re.MULTILINE)


@pytest.mark.parametrize("name", NAMES)
def test_step_3(name):
    done = subprocess.run(["node", str(TESTS / "auth_page.js"), str(SCRIPTS), name],
                          capture_output=True, encoding="utf-8", timeout=30)
    assert done.returncode == 0, done.stderr
