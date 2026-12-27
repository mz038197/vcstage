"""The front matter of a SKILL.md: the texts between its two lines "---". This reads only the part of YAML that such a text needs,
so that VCStage needs no package for it (docs/adr/0019).

- A text in one line, in quotes, in a block (> and |), or one that goes on in the next lines.
- Only a key at the start of a line counts. A key of another field, such as metadata, does not.
- Text without quotes can have a colon, and it can start with any sign. YAML refuses that, but people write it.
- Not here: anchors, tags, lists and objects. They stay the text that they are.
Spaces and lines at both ends of a text do not count. So + and - of a block make no difference.
"""

from __future__ import annotations

import re

BLOCK = re.compile(r"([>|])(?:[+-]?([1-9])?|([1-9])[+-])(?:[ \t]+#.*)?[ \t]*")
DOUBLE = re.compile(r'"((?:[^"\\]|\\.)*)"', re.DOTALL)
SINGLE = re.compile(r"'((?:[^']|'')*)'")
NEXT_LINES = r"\n(?:[ \t]*\n)*[ \t]*"   # the end of a line, the empty lines after it, and the start of the next one
FOLD = re.compile(rf"[ \t]*{NEXT_LINES}")
# In double quotes: \ at the end of a line, another \, or the end of a line
SPECIAL = re.compile(rf"\\({NEXT_LINES})|\\(x[0-9a-fA-F]{{2}}|u[0-9a-fA-F]{{4}}|U[0-9a-fA-F]{{8}}|.)|([ \t]*{NEXT_LINES})")
SIGNS = {"0": "\0", "a": "\a", "b": "\b", "t": "\t", "\t": "\t", "n": "\n", "v": "\v", "f": "\f", "r": "\r", "e": "\x1b", " ": " ",
         '"': '"', "/": "/", "\\": "\\", "N": "\x85", "_": "\xa0", "L": "\u2028", "P": "\u2029"}
NOTHING = ("null", "Null", "NULL", "~")


class NotClear(Exception):
    """The text is there, but nobody can say where it ends."""


def split(text: str) -> tuple[list[str], str]:
    """The lines of the front matter, and the text after it. Without a complete front matter, there are no lines."""
    lines = re.split(r"\r\n|\r|\n", text)
    ends = [number for number, line in enumerate(lines) if line.rstrip(" \t") == "---"][:2]
    if len(ends) < 2 or ends[0] != 0:
        return [], text
    return lines[1:ends[1]], "\n".join(lines[ends[1] + 1:])


def value(front: list[str], key: str) -> str:
    """The text of this key, or "" when it is not there or empty. It can raise NotClear."""
    for number, line in enumerate(front):
        if found := re.fullmatch(rf"([\"']?){key}\1[ \t]*:(?:[ \t]+(.*))?", line):
            return _text([found[2] or "", *_that_belong(front[number + 1:])]).strip()
    return ""


def _that_belong(lines: list[str]) -> list[str]:
    """The next lines of the same value: they are empty or start with a space. A comment can be between them."""
    for number, line in enumerate(lines):
        if line[:1] not in ("", " ", "\t", "#"):
            if not re.match(r"[^#]*?:([ \t]|$)", line):   # not the next key: a line without the space that it needs
                raise NotClear
            return lines[:number]
    return lines


def _text(lines: list[str]) -> str:
    while lines and re.fullmatch(r"[ \t]*(#.*)?", lines[0]):   # the value starts on one of the next lines
        lines = lines[1:]
    if not lines:
        return ""
    first = lines[0].lstrip(" \t")
    if block := BLOCK.fullmatch(first):
        return _block(lines[1:], block[1] == ">", int(block[2] or block[3] or 0))
    if first[0] in "\"'":
        return _quoted("\n".join([first, *lines[1:]]), first[0])
    return _plain(lines)


def _check_the_end(lines: list[str]) -> None:
    """After a text, there can be only comments. Without this check, the agent could get half a text."""
    if any(line.strip(" \t") and not re.match(r"[ \t]*#", line) for line in lines):
        raise NotClear


def _plain(lines: list[str]) -> str:
    texts = []
    for number, line in enumerate(lines):
        comment = re.search(r"(^|[ \t])#", line)
        texts.append(line[:comment.start()] if comment else line)
        if comment:
            _check_the_end(lines[number + 1:])
            break
    text = "\n".join(texts).strip(" \t\n")
    return "" if text in NOTHING else FOLD.sub(_join, text)


def _quoted(text: str, quote: str) -> str:
    found = (DOUBLE if quote == '"' else SINGLE).match(text)
    if not found or any(line.strip(" \t") and not re.match(r"[ \t]+#", line) for line in text[found.end():].split("\n")):
        raise NotClear   # no quote at the end, or more text after it
    if quote == "'":
        return FOLD.sub(_join, found[1]).replace("''", "'")
    text = SPECIAL.sub(_special, found[1])
    # \ud83d\ude00 is one letter in two halves. A half one alone could not go to the agent
    return text.encode("utf-16-le", "surrogatepass").decode("utf-16-le", "replace")


def _special(found: re.Match) -> str:
    if found[1] is not None:
        return "\n" * (found[1].count("\n") - 1)
    if found[3] is not None:
        return _join(found)
    code = found[2]
    if len(code) == 1:
        return SIGNS.get(code, "\\" + code)   # YAML does not know the others, for example in C:\課堂
    try:
        return chr(int(code[1:], 16))
    except (ValueError, OverflowError):   # there is no such letter
        raise NotClear from None


def _join(found: re.Match) -> str:
    """One new line is a space. Each empty line is a new line."""
    return "\n" * (found[0].count("\n") - 1) or " "


def _block(lines: list[str], folded: bool, indent: int) -> str:
    texts = []
    for number, line in enumerate(lines):
        spaces = len(line) - len(line.lstrip(" "))
        if spaces == len(line):   # an empty line
            texts.append(line[indent:] if indent else "")
            continue
        indent = indent or spaces
        if spaces < indent or not indent:
            _check_the_end(lines[number:])
            break
        texts.append(line[indent:])
    return _folded(texts) if folded else "\n".join(texts)


def _folded(lines: list[str]) -> str:
    """As _join(), but a line that starts with a space stays a line of its own."""
    text, empty, before = "", 0, None
    for line in lines:
        if not line:
            empty += 1
            continue
        if before is not None:
            alone = line[0] in " \t" or before[0] in " \t"
            text += "\n" * (empty + 1) if alone else "\n" * empty or " "
        text, empty, before = text + line, 0, line
    return text
