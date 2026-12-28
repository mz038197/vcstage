"""The checker fails the test that left a reply, and says that a reply was left (VC-758)."""

import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


def test_the_checker_fails_a_test_that_leaves_a_reply():
    done = subprocess.run(
        [sys.executable, "-m", "pytest", str(HERE / "left_reply_for_checker.py"), "-q", "--tb=short"],
        cwd=HERE.parent, capture_output=True, text=True, encoding="utf-8")
    said = done.stdout + done.stderr
    assert done.returncode != 0, said
    assert "回覆" in said
