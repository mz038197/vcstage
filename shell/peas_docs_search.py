"""Find a part in the 參考資料, and read one of them part by part (docs/adr/0020). It searches by words, without vectors.

search() and read_part() give the text for the model. They raise nothing: when something is wrong, the text says what, and the
agent goes on. Each rule of the search is in one function or in one number here.
"""

from __future__ import annotations

import math
import re
from bisect import bisect_right
from dataclasses import dataclass

from .peas_docs import KIND, TOO_MANY, Doc, Found, same_characters

MOST_FOUND = 4_000   # characters of one search, with all that is around the parts
MOST_READ = 8_000    # and of one read
MOST_WORDS, LONGEST_WORD = 10, 50   # of one search
PART = 400           # characters of one part, at most
AFTER = 200          # characters after a part that count too, so that a word across two parts is found
ROOM = 100           # characters for the lines around the text
MOST_UNUSABLE = 1_000   # characters about the files that nobody can use, in MOST_FOUND

CHINESE = "\u3005\u3007\u3040-\u30ff\u3100-\u312f\u3400-\u9fff\uf900-\ufaff\U00020000-\U0003ffff"   # with the letters of Japanese
SPACE_IN_CHINESE = re.compile(rf"(?<=[{CHINESE}])\s+|\s+(?=[{CHINESE}])")   # also next to a number: 「第 5 條」 is 「第5條」
PAIR = re.compile(rf"(?=([{CHINESE}]\w|\w[{CHINESE}]))")   # two characters next to each other, and one of them is Chinese
OTHER_WORD = re.compile(rf"[^\W{CHINESE}]{{2,}}")          # for example an English word: it stays whole
ENDS = ("\n\n", "\n", "。", "！", "？", "!", "?", ". ")     # where a part can end, the best one first

NO_FILES = "現在沒有可以用的參考資料。請告訴學生。"
WRONG_WORDS = f"words 要是 1 到 {MOST_WORDS} 個詞，每個最多 {LONGEST_WORD} 字。請改好再找。"
OTHER_WORDS = "請換相近的說法再找。換過還是找不到，就告訴學生參考資料裡沒有。"


@dataclass(frozen=True)
class Part:
    """start: its first character in the text of the doc, from 0. own: the length of its own text in looked_at."""
    doc: Doc
    start: int
    end: int
    looked_at: str
    own: int


# --- the search


def search(found: Found, words) -> str:
    """The best parts for these words, with the name of the file and the place."""
    docs = found.usable
    if not docs:
        return "\n".join([NO_FILES, *_unusable(found)])
    asked = _words(words)
    if asked is None:
        return WRONG_WORDS
    parts = [part for doc in docs for part in _parts(doc)]
    whole, score, longer, missing = [0] * len(parts), [0.0] * len(parts), set(), []
    for word, form in asked.items():
        there = _with(parts, form)
        for number in there:
            whole[number] += 1
        if not there:
            missing.append(word)
        for piece in [form] if there else _pieces(form):
            hits = there or _with(parts, piece)
            for number, crosses in hits.items():
                score[number] += math.log(1 + len(parts) / len(hits))   # a rare word counts more
                if crosses:
                    longer.add(number)
    names = "、".join(f"「{word}」" for word in missing)
    best = sorted((number for number in range(len(parts)) if score[number]), key=lambda number: (-whole[number], -score[number], number))
    if not best:
        return "\n".join([f"參考資料裡沒有找到{names}。{OTHER_WORDS}", *_unusable(found)])
    first = [f"沒有找到整個詞：{names}。有些段落可能只符合一部分，不一定有關。"] if missing else []
    return _listed(first, [_shown(parts[number], number in longer) for number in best], _unusable(found, only_broken=not missing))


def _unusable(found: Found, only_broken: bool = False) -> list[str]:
    """What the model reads about the files that nobody can use, or []: the answer can be in one of them. The broken ones are first,
    because one can break during the answer. The others never worked here, so they do not count when each word was found."""
    never = (TOO_MANY, KIND)
    files = sorted((one for one in found.unusable if not only_broken or one.reason not in never),
                   key=lambda one: never.index(one.reason) + 1 if one.reason in never else 0)
    said, left = [], MOST_UNUSABLE - ROOM
    for one in files:
        said.append(f"「{one.name}」{one.reason}")
        left -= len(said[-1]) + 1
        if left < 0:
            said.pop()
            break
    more = f"；還有 {len(files) - len(said)} 份" if len(said) < len(files) else ""
    return [f"這些檔案不能用，所以沒有找：{'；'.join(said)}{more}。要找的可能在裡面時，請告訴學生。"] if files else []


def _words(words) -> dict[str, str] | None:
    """{the word: the form for the search}, or None when they are wrong. One text counts as one word."""
    words = [words] if isinstance(words, str) else words
    if not isinstance(words, list) or not all(isinstance(word, str) for word in words):
        return None
    clean = {word: form for word in (" ".join(same_characters(word).split()) for word in words) if (form := _form(word))}
    return clean if 0 < len(clean) <= MOST_WORDS and all(len(word) <= LONGEST_WORD for word in clean) else None


def _form(text: str) -> str:
    """The form for the search. It has no letter case and no line break, and no space next to a Chinese character."""
    return re.sub(r"\s+", " ", SPACE_IN_CHINESE.sub("", text.casefold()))


def _pieces(form: str) -> set[str]:
    """What to look for when nobody has the whole word."""
    return ({*PAIR.findall(form), *OTHER_WORD.findall(form)}) - {form}


def _with(parts: list[Part], piece: str) -> dict[int, bool]:
    """{the number of a part where this piece starts: does it go on after the part?}"""
    found = {}
    for number, part in enumerate(parts):
        place = part.looked_at.find(piece)
        if 0 <= place < part.own:
            found[number] = place + len(piece) > part.own
    return found


def _parts(doc: Doc) -> list[Part]:
    """A part has text of one page only, so its page is right."""
    parts = []
    for start, page_end in _pages(doc):
        while start < page_end:
            end = _end(doc.text, start, page_end)
            own = _form(doc.text[start:end].rstrip())   # a space at the end can be gone in looked_at
            if own:
                parts.append(Part(doc, start, end, _form(doc.text[start:end + AFTER]), len(own)))
            start = end
    return parts


def _pages(doc: Doc) -> list[tuple[int, int]]:
    """(start, end) of each page. A file without pages is one."""
    starts = doc.pages or (0,)
    return list(zip(starts, (*starts[1:], len(doc.text))))


def _end(text: str, start: int, page_end: int) -> int:
    """A part ends at the end of a paragraph, a line or a sentence, when there is one in its second half."""
    most = start + PART
    if most >= page_end:
        return page_end
    for mark in ENDS:
        place = text.rfind(mark, start + PART // 2, most)
        if place >= 0:
            return place + len(mark)
    return most


def _shown(part: Part, longer: bool) -> str:
    text = part.doc.text[part.start:part.end + (AFTER if longer else 0)].rstrip()
    return f"【{part.doc.name}｜{_page_words(part.doc, part.start, part.start + len(text))}從第 {part.start + 1} 字】\n{text.strip()}"


def _page_words(doc: Doc, start: int, end: int) -> str:
    if not doc.pages:
        return ""
    first, last = bisect_right(doc.pages, start), bisect_right(doc.pages, end - 1)
    return f"第 {first} 頁｜" if first == last else f"第 {first} 到 {last} 頁｜"


def _listed(first: list[str], shown: list[str], last: list[str]) -> str:
    """As many of shown as there is room for."""
    lines, left = first, MOST_FOUND - ROOM - sum(map(len, first + last))
    for number, text in enumerate(shown):
        left -= len(text) + 2   # with the empty line before it
        if left < 0:
            lines.append(f"還有 {len(shown) - number} 個段落沒有列出來。要找的不在上面時，請換更準的詞再找。")
            break
        lines.append(text)
    return "\n\n".join(lines + last)


# --- one file


def read_part(found: Found, name, start) -> str:
    """The text of this file from the character start on, and where to go on. start: from 1."""
    doc = _named(found.usable, name)
    if doc is None or doc.name != name and any(one.name == name for one in found.unusable):   # the exact name wins
        return _no_such_file(found, name)
    start = int(start) if isinstance(start, str) and re.fullmatch(r"[0-9]{1,9}", start) else start
    if type(start) is not int or not 1 <= start <= len(doc.text):
        return f"start 不對。「{doc.name}」有 {len(doc.text)} 字，start 要是 1 到 {len(doc.text)}。"
    text, end = _with_pages(doc, start - 1, MOST_READ - ROOM - len(doc.name))
    more = f"後面還有。接著讀請用 start={end + 1}" if end < len(doc.text) else "後面沒有了"
    return f"【{doc.name}｜第 {start} 到 {end} 字，共 {len(doc.text)} 字】\n{text}\n（{more}）"


def _with_pages(doc: Doc, start: int, room: int) -> tuple[str, int]:
    """The text from here on, with a line before each page that has text, and where it ends. room: for both."""
    if not doc.pages:
        end = min(start + room, len(doc.text))
        return doc.text[start:end], end
    said, end = [], start
    for number, (page_start, page_end) in enumerate(_pages(doc), start=1):
        if page_end <= start:
            continue
        text = doc.text[max(page_start, start):page_end]
        mark = f"〔第 {number} 頁〕\n" if text.strip() else ""
        room -= len(mark)
        if room <= 0:
            break
        said.append(mark + text[:room])
        end = max(page_start, start) + len(text[:room])
        room -= len(text)
        if room <= 0:
            break
    return "".join(said), end


def _named(listed: list, name):
    """The one with this name, or None. Only a name of the list counts, so no path gets to a file."""
    if not isinstance(name, str):
        return None
    return next((one for one in listed if one.name == name), None) or next(
        (one for one in listed if same_characters(one.name) == same_characters(name)), None)   # a model writes the usual form


def _no_such_file(found: Found, name) -> str:
    broken = _named(found.unusable, name)
    if not found.usable and not broken:
        return NO_FILES
    why = f"「{broken.name}」不能用：{broken.reason}。請告訴學生。" if broken else "沒有這個名字的參考資料。name 只能是下面的名字，不能是路徑。"
    return "\n".join([why, *(["現在有："] if found.usable else []), *(f"- {doc.name}" for doc in found.usable)])
