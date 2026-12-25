"""A stand-in for uv: python fake_uv.py <control folder> <the words for uv>. It uses no network.

In the control folder: calls.jsonl gets the words of each call. The file "broken" has the text of an error for `pip install`,
and `pip install` waits while the file "wait" exists.
"""

import json
import sys
import time
import venv
from pathlib import Path

control, words = Path(sys.argv[1]), sys.argv[2:]
with (control / "calls.jsonl").open("a", encoding="utf-8") as calls:
    calls.write(json.dumps(words) + "\n")
if words[0] == "venv":
    venv.create(words[-1], with_pip=False)
elif words[:2] == ["pip", "install"]:
    print("Resolved 85 packages in 2.05s\nDownloading lxml (3.9MiB)\nDownloading openai (2.7MiB)\n Downloaded lxml",
          file=sys.stderr, flush=True)
    while (control / "wait").exists():
        time.sleep(0.02)
    if (control / "broken").exists():
        sys.exit((control / "broken").read_text(encoding="utf-8"))
    environment = Path(words[words.index("--python") + 1]).parent.parent
    place = next(path for path in environment.rglob("site-packages") if path.is_dir())
    (place / "peas_agent.py").write_text((control / "peas_agent.py").read_text(encoding="utf-8"), encoding="utf-8")
