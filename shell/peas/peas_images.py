"""The images that the agents save in stage/images/, and how VCStage knows them: such an image does not load the stage again.

The PEAS program saves an image, and VCStage watches the folder (check_stage in shell/server.py). So the program first writes a
note with the time and the size of the complete file, and only then moves the file into the stage. The notes are in
.vcstage/peas/images/, so a second VCStage with the same project knows the image too.

VCStage and the PEAS program both import this file, so only the standard library is here.
"""

from __future__ import annotations

import json
import os
import time
from datetime import datetime
from pathlib import Path

FOLDER = ("stage", "images")
NOTE_SECONDS = 3600   # VCStage looks about once a second, so an older note has no use
RETRY_SECONDS = (0.05, 0.1, 0.2, 0.5, 1)   # on Windows, a virus scanner can hold a new file for a moment


def save(data: bytes, kind: str, project: Path) -> Path:
    """A new file in stage/images/. Its name has nothing from outside, and it never takes the place of another file."""
    folder, notes = project.joinpath(*FOLDER), _notes(project)
    folder.mkdir(parents=True, exist_ok=True)
    notes.mkdir(parents=True, exist_ok=True)
    _remove_old(notes)
    name, number = f"image-{datetime.now():%Y%m%d-%H%M%S}", 0
    while True:
        number += 1
        path = folder / f"{name}{f'-{number}' if number > 1 else ''}.{kind}"
        note, part = _note(notes, path), notes / f"{path.name}.part"
        try:
            note.open("xb").close()   # from here on, no other reply takes this name
        except FileExistsError:
            continue
        try:
            if path.exists():
                raise FileExistsError
            part.write_bytes(data)
            note.write_text(json.dumps(_stamp(part)), encoding="utf-8")
            _move(part, path)
        except OSError as error:   # a full disk, for example: no half image stays
            part.unlink(missing_ok=True)
            note.unlink(missing_ok=True)
            if not isinstance(error, FileExistsError):
                raise
        else:
            return path


def is_saved(project: Path, path: Path, stamp: tuple[int, int]) -> bool:
    """Did an agent save this file, and is it still the same one? stamp: its change time in ns and its size."""
    if path.parent != project.joinpath(*FOLDER):
        return False
    try:
        return json.loads(_note(_notes(project), path).read_text(encoding="utf-8")) == list(stamp)
    except (OSError, ValueError):
        return False


def _notes(project: Path) -> Path:
    return project / ".vcstage" / "peas" / "images"


def _note(notes: Path, path: Path) -> Path:
    return notes / f"{path.name}.json"


def _stamp(file: Path) -> list[int]:
    found = file.stat()
    return [found.st_mtime_ns, found.st_size]


def _move(part: Path, path: Path) -> None:
    """The change time stays. Windows refuses a name that is there. Other systems do not, so save() looks first."""
    for seconds in (*RETRY_SECONDS, None):
        try:
            return os.rename(part, path)
        except PermissionError:
            if seconds is None:
                raise
        time.sleep(seconds)


def _remove_old(notes: Path) -> None:
    for file in notes.iterdir():
        try:
            if time.time() - file.stat().st_mtime > NOTE_SECONDS:
                file.unlink()
        except OSError:   # another reply removed it
            pass
