"""The 圖片 in the chat on the right, on the screen (VC-693). chat_images_page.js has the tests.
They run the scripts of index.html in Node, as test_agent_source_page.py does.
"""

import re
import subprocess
from pathlib import Path

import pytest

TESTS = Path(__file__).resolve().parent
SCRIPTS = TESTS.parent / "shell" / "static" / "js"
LIST = (TESTS / "chat_images_page.js").read_text(encoding="utf-8").split("const tests = {")[1]
NAMES = re.findall(r"^  async (\w+)\(\)", LIST, re.MULTILINE)


@pytest.mark.parametrize("name", NAMES)
def test_the_images(name):
    done = subprocess.run(["node", str(TESTS / "chat_images_page.js"), str(SCRIPTS), name],
                          capture_output=True, encoding="utf-8", timeout=30)
    assert done.returncode == 0, done.stderr
