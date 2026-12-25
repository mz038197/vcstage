"""The groups of the workflow Tests (.github/workflows/tests.yml).

    uv run python tests/groups.py run 2 6 results/tests.xml   run group 2 of 6
    uv run python tests/groups.py check results               make sure that all groups together ran each test once

pytest gives the test files, so a new test file goes into a group by itself.
"""

from __future__ import annotations

import re
import subprocess
import sys
from collections import Counter
from pathlib import Path
from xml.etree import ElementTree

SECONDS_PER_TEST = 0.4   # all tests in series: about 14 minutes for 2100 tests
# Files with some slow tests: the seconds to add. This only balances the groups. A file that is not here also runs.
SLOW = {"tests/test_publish_template.py": 45, "tests/test_my_tools_use.py": 20, "tests/test_my_tools_stdio.py": 17,
        "tests/test_groups.py": 30, "tests/test_my_tools_port.py": 12, "tests/test_my_tools_stop.py": 10,
        "tests/test_db.py": 7, "tests/test_update_vcstage.py": 230, "tests/test_update_packages.py": 100,
        "tests/test_update_restore.py": 180,
        "tests/test_peas_real.py": 140}   # it installs the packages of PEAS, and each test starts the program


def collect(folder: Path) -> dict[str, int]:
    """Each test file, and how many tests pytest finds in it."""
    done = subprocess.run(["pytest", "--collect-only", "-qq"], cwd=folder, capture_output=True)
    said = done.stdout.decode("utf-8", "replace")
    if done.returncode:
        raise SystemExit(f"pytest cannot collect the tests:\n{ascii_only(said)}")
    return {file: int(count) for file, count in re.findall(r"^(\S+\.py): (\d+)\r?$", said, re.MULTILINE)}


def plan(counts: dict[str, int], total: int) -> list[list[str]]:
    """Put the slowest file first into the group that has the least work."""
    seconds = {file: count * SECONDS_PER_TEST + SLOW.get(file, 0) for file, count in counts.items()}
    groups: list[list[str]] = [[] for _ in range(total)]
    for file in sorted(seconds, key=lambda file: (-seconds[file], file)):
        min(groups, key=lambda group: sum(seconds[other] for other in group)).append(file)
    return groups


def problems_in(counts: dict[str, int], results: Path) -> list[str]:
    """The tests that did not run exactly one time, and the skipped tests."""
    cases = [case for file in sorted(results.rglob("*.xml")) for case in ElementTree.parse(file).iter("testcase")]
    # "tests.test_db" is tests/test_db.py. In a class it is "tests.test_db.TestClass".
    ran = Counter(file for case in cases for file in counts
                  if f"{case.get('classname')}.".startswith(file.removesuffix(".py").replace("/", ".") + "."))
    return ([f"{file}: {count} tests, but {ran[file]} ran" for file, count in counts.items() if ran[file] != count]
            + [f"skipped: {case.get('classname')} {case.get('name')}" for case in cases
               if case.find("skipped") is not None])


def ascii_only(text: str) -> str:
    return text.encode("ascii", "backslashreplace").decode()   # a pipe on Windows is not UTF-8 by default


def main() -> int:
    match sys.argv[1:]:
        case ["run", number, total, result]:
            files = plan(collect(Path.cwd()), int(total))[int(number) - 1]
            return subprocess.run(["pytest", "-q", "-rs", f"--junitxml={result}", *files]).returncode
        case ["check", results]:
            counts = collect(Path.cwd())
            problems = problems_in(counts, Path(results))
            print(ascii_only("\n".join(problems)) if problems else f"All {sum(counts.values())} tests ran.")
            return 1 if problems else 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main())
