"""The 參考資料 in the window of a PEAS agent (docs/adr/0020). They are the same for each agent, and they are no setting of it:
儲存 does not know them."""

from __future__ import annotations

from pathlib import Path

from . import peas_docs
from .peas_tools import name_for_window

NO_FILE = f"還沒有，可以放在 {'/'.join(peas_docs.PLACE)}/"


def shown(root: Path) -> dict:
    """What peas-docs.js draws: {files: [{name, reason}], note}. root: the project folder.
    reason: why nobody can use the file, or None. The usable ones come first. note: the text when there is no file, or None."""
    found = peas_docs.read(root)
    files = [*((one.name, None) for one in found.usable), *((one.name, one.reason) for one in found.unusable)]
    return {"files": [{"name": name_for_window(name), "reason": reason} for name, reason in files],
            "note": None if files else NO_FILE}
