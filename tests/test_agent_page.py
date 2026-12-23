"""The window of one agent on the screen (VC-504), and the names of step 2 that open it. agent_page.js has the tests. They run
the scripts of shell/static in Node, as test_auth_page.py does for step 3. The light is CSS, so its rules are read here.
"""

import re
import subprocess
from pathlib import Path

import pytest

TESTS = Path(__file__).resolve().parent
STATIC = TESTS.parent / "shell" / "static"
LIST = (TESTS / "agent_page.js").read_text(encoding="utf-8").split("const tests = {")[1]
NAMES = re.findall(r"^  async (\w+)\(\)", LIST, re.MULTILINE)
STYLE = re.sub(r"/\*.*?\*/", "", (STATIC / "css" / "style.css").read_text(encoding="utf-8"), flags=re.DOTALL)


@pytest.mark.parametrize("name", NAMES)
def test_the_window_of_an_agent(name):
    done = subprocess.run(["node", str(TESTS / "agent_page.js"), str(STATIC), name],
                          capture_output=True, encoding="utf-8", timeout=30)
    assert done.returncode == 0, done.stderr


def test_the_green_light_of_an_agent_is_still_and_only_red_breathes():
    [still] = re.findall(r"^\.light\.good\.lit::before\{([^}]*)\}", STYLE, re.MULTILINE)
    assert "animation:none" in still and re.search(r"opacity:\.\d+", still)
    # step 3 has the same light without "lit". Its look does not change (VC-498)
    assert ".light:is(.good,.red)::before{" in STYLE and "animation:glow 4s" in STYLE


def test_with_reduced_motion_nothing_moves():
    assert re.search(r"@media \(prefers-reduced-motion:reduce\)\{\.light:is\(\.good,\.red\)::before\{animation:none\}\}", STYLE)
