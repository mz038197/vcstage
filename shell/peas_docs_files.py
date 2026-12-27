"""The process that reads one PDF or Word file of the 參考資料 (docs/adr/0020): python -m shell.peas_docs_files <folder> <kind>

shell/peas_docs_store.py starts it and stops it when it takes too long. It reads file from <folder>, and writes result.json there:
{"pages": [the text of each page]} or {"reason": one of the texts of shell/peas_docs.py}. A Word file has one page here, because
its real pages are not in the file.

These files can come from anybody. So nothing here trusts what a file says about itself, for example its size.
"""

from __future__ import annotations

import io
import json
import posixpath
import signal
import sys
import zipfile
from pathlib import Path
from xml.parsers import expat

from . import peas_docs, peas_docs_store
from .peas_docs import Unusable

MOST_UNPACKED = peas_docs.MOST_UNPACKED_MB * 1024 * 1024
PIECE = 64 * 1024   # bytes
OLD_OFFICE = bytes.fromhex("D0CF11E0A1B11AE1")   # the start of a .doc, and of a .docx with a password
LOCKED = "EncryptedPackage".encode("utf-16-le")   # only the second one has it
# The elements of Word whose text does not count: pictures and text boxes, the same thing again for an old Word, text that somebody
# moved away, and the small letters over a word (注音), which would cut the word
NOT_THE_TEXT = {"drawing", "pict", "object", "txbxContent", "Fallback", "moveFrom", "rt"}
SIGNS = {"tab": "\t", "br": "\n", "cr": "\n", "noBreakHyphen": "-"}
CELL_END = " | "


def main(folder: Path, kind: str) -> None:
    if hasattr(signal, "alarm"):   # not on Windows: there it ends together with VCStage
        signal.alarm(int(peas_docs_store.SECONDS) + 5)
    try:
        answer = {"pages": _read(kind, (folder / "file").read_bytes())}
    except Unusable as unusable:
        answer = {"reason": str(unusable)}
    (folder / "result.json").write_text(json.dumps(answer), encoding="utf-8")


def _read(kind: str, content: bytes) -> list[str]:
    try:
        return _pdf(content) if kind == ".pdf" else [peas_docs.checked(peas_docs.one_form(_docx(content)))]
    except (Unusable, MemoryError):   # the memory of the computer says nothing about the file
        raise
    except Exception:   # a broken file can lead to any error
        raise Unusable(peas_docs.CANNOT_OPEN) from None


# --- PDF


def _pdf(content: bytes) -> list[str]:
    try:
        from pypdf import PdfReader
        from pypdf.errors import DependencyError, LimitReachedError
    except ImportError:
        raise Unusable(peas_docs.NO_PYPDF) from None
    try:
        reader = PdfReader(io.BytesIO(content))
        if reader.is_encrypted and not reader.decrypt(""):   # "": only a change of the file needs a password
            raise Unusable(peas_docs.PASSWORD)
        pages, length = [], 0
        for page in reader.pages:
            pages.append(peas_docs.one_form(_letters(page.extract_text())))
            length += len(pages[-1])
            if length > peas_docs.MOST_CHARACTERS:   # the other pages would only take time
                raise Unusable(peas_docs.TOO_LONG)
    except DependencyError:   # nobody can open this kind of password here
        raise Unusable(peas_docs.PASSWORD) from None
    except LimitReachedError:
        raise Unusable(peas_docs.UNPACKED) from None
    if not pages:
        raise Unusable(peas_docs.CANNOT_OPEN)
    if not any(page.strip() for page in pages):
        raise Unusable(peas_docs.SCAN)
    return pages


def _letters(text: str) -> str:
    """A broken table of letters can give half a letter, which nobody could write into an answer."""
    return text.encode("utf-8", "replace").decode("utf-8")


# --- Word


def _docx(content: bytes) -> str:
    if content.startswith(OLD_OFFICE):
        raise Unusable(peas_docs.PASSWORD if LOCKED in content else peas_docs.CANNOT_OPEN)
    with zipfile.ZipFile(io.BytesIO(content)) as packed:
        links, words = _Links(), _Words()
        left = _parse(packed, "_rels/.rels", MOST_UNPACKED, links)
        _parse(packed, posixpath.normpath(links.document.lstrip("/")), left, words)
    return "".join(words.text)


def _parse(packed: zipfile.ZipFile, name: str, left: int, handler) -> int:
    """Give the elements of this part to the handler, piece by piece. left: how many bytes it can have. How many are left then?"""
    part = packed.getinfo(name)
    if part.flag_bits & 1:
        raise Unusable(peas_docs.PASSWORD)
    if part.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):   # Word has only these. The others unpack without a limit
        raise Unusable(peas_docs.CANNOT_OPEN)
    parser = expat.ParserCreate(namespace_separator=" ")
    parser.buffer_text = True
    parser.StartDoctypeDeclHandler = _no_doctype
    parser.StartElementHandler, parser.EndElementHandler = handler.start, handler.end
    parser.CharacterDataHandler = handler.data
    with packed.open(part) as stream:
        while piece := stream.read(PIECE):
            left -= len(piece)
            if left < 0:
                raise Unusable(peas_docs.UNPACKED)
            parser.Parse(piece)
    parser.Parse(b"", True)
    return left


def _no_doctype(*_about) -> None:
    """Word never writes one. It can define entities, and a few of them can become gigabytes of text."""
    raise Unusable(peas_docs.CANNOT_OPEN)


class _Links:
    """document: the name of the part with the text. Word on the web does not call it word/document.xml."""
    document = "word/document.xml"

    def start(self, _name: str, about: dict[str, str]) -> None:
        if about.get("Type", "").endswith("/officeDocument"):
            self.document = about["Target"]

    def end(self, _name: str) -> None:
        pass

    def data(self, _text: str) -> None:
        pass


class _Words:
    """The text of the document. A paragraph is one line, and a row of a table too."""

    def __init__(self):
        self.text: list[str] = []
        self._in_text = False
        self._skipped = 0   # how many open elements, from one of NOT_THE_TEXT on
        self._cells = 0     # how many open cells: a cell can hold a table

    def start(self, name: str, _about) -> None:
        name = name.rpartition(" ")[2]
        if self._skipped or name in NOT_THE_TEXT:
            self._skipped += 1
        elif name == "t":
            self._in_text = True
        elif name == "tc":
            self._cells += 1
        elif name == "tabs":   # the places of the tabs, and no tab
            self._skipped += 1
        elif name in SIGNS:
            self.text.append(SIGNS[name])

    def end(self, name: str) -> None:
        name = name.rpartition(" ")[2]
        if self._skipped:
            self._skipped -= 1
        elif name == "t":
            self._in_text = False
        elif name == "p":
            self.text.append(" " if self._cells else "\n")
        elif name == "tc":
            self._cells -= 1
            while self.text and self.text[-1] == " ":   # of the last paragraph of the cell
                self.text.pop()
            self.text.append(CELL_END)
        elif name == "tr":
            if self.text and self.text[-1] == CELL_END:
                self.text.pop()
            self.text.append(" " if self._cells else "\n")

    def data(self, text: str) -> None:
        if self._in_text and not self._skipped:
            self.text.append(text)


if __name__ == "__main__":
    main(Path(sys.argv[1]), sys.argv[2])
