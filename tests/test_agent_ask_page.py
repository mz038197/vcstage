"""agent.ask of stage/agent.js in a page of the student. agent_ask_page.js has the tests, and they run in Node."""

import re
import subprocess
from pathlib import Path

import pytest

TESTS = Path(__file__).resolve().parent
AGENT_JS = TESTS.parent / "stage" / "agent.js"
LIST = (TESTS / "agent_ask_page.js").read_text(encoding="utf-8").split("const tests = {")[1]
NAMES = re.findall(r"^  async (\w+)\(\)", LIST, re.MULTILINE)


@pytest.mark.parametrize("name", NAMES)
def test_agent_ask(name):
    done = subprocess.run(["node", str(TESTS / "agent_ask_page.js"), str(AGENT_JS), name],
                          capture_output=True, encoding="utf-8", timeout=30)
    assert done.returncode == 0, done.stderr


def test_the_comment_tells_about_the_images():
    comment = AGENT_JS.read_text(encoding="utf-8").split("const agent =")[0]
    for text in ("images: [", '"bad_images"', "最多 3 張", "JPG、PNG 或 WebP", "20 MB", '"images_refused"'):
        assert text in comment
