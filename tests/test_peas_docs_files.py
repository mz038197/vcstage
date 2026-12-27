"""PDF and Word files as 參考資料 (docs/adr/0020). The tests go through the same entries as test_peas_docs.py. The process that reads
these files is the real one. What it says about itself comes from a sitecustomize.py that only the tests put there."""

import json
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest
from fake_router import router  # noqa: F401 (a fixture)
from peas_project import is_running, peas, until  # noqa: F401 (peas is a fixture)
from reference_files import docx, locked_pdf, p, pdf, table
from test_peas_docs import docs, files_in, problems, put, read, search  # noqa: F401 (docs is a fixture)

from shell import peas_docs, peas_docs_store

REPO = Path(__file__).resolve().parent.parent


def pages_in(said):
    """The pages of the found parts, in their order."""
    return re.findall(r"｜(第 [\d 到]+ 頁)｜", said)


# --- PDF


@pytest.mark.parametrize("way", ["chat", "page"])
def test_the_agent_finds_a_part_of_a_pdf_with_its_page(docs, way):  # noqa: F811
    put(docs, "手冊.pdf", pdf("封面", "", "上課遲到三次就要打掃教室。\n請假要先告訴老師。", "社團在星期三。"))
    said = search(docs, "遲到", way=way)
    assert "上課遲到三次就要打掃教室。" in said and files_in(said) == ["手冊.pdf"]
    assert pages_in(said) == ["第 3 頁"]   # an empty page counts too
    assert pages_in(search(docs, "社團", way=way)) == ["第 4 頁"]
    assert "手冊.pdf" in docs.starts()[-1]["instructions"]


def test_other_forms_and_a_line_break_in_a_pdf_are_found(docs):  # noqa: F811
    put(docs, "手冊.pdf", pdf("在活動中⼼集合。", "先到圖書\n館再出發。"))   # U+2F3C, as Chrome writes it
    said = search(docs, "活動中心")
    assert "在活動中心集合。" in said and pages_in(said) == ["第 1 頁"] and "沒有找到" not in said
    said = search(docs, "圖書館")
    assert "先到圖書\n館再出發。" in said and pages_in(said) == ["第 2 頁"] and "沒有找到" not in said


def test_a_word_across_two_pages_has_both_pages(docs):  # noqa: F811
    put(docs, "手冊.pdf", pdf("我們去圖書", "館看書。", "老師也去。"))
    said = search(docs, "圖書館")
    assert files_in(said) == ["手冊.pdf"] and pages_in(said) == ["第 1 到 3 頁"] and "館看書" in said


def test_a_word_at_the_start_of_a_page_belongs_only_to_that_page(docs):  # noqa: F811
    put(docs, "手冊.pdf", pdf("第一章在這裡", "遲到要打掃"))
    assert pages_in(search(docs, "遲到")) == ["第 2 頁"]


def test_the_read_of_a_pdf_shows_where_each_page_starts(docs):  # noqa: F811
    put(docs, "手冊.pdf", pdf("封面", "", "上課遲到三次。", "社團在星期三。"))
    said = read(docs, "手冊.pdf")
    assert re.findall(r"〔(.+?)〕\n(.+)", said) == [("第 1 頁", "封面"), ("第 3 頁", "上課遲到三次。"), ("第 4 頁", "社團在星期三。")]
    place = int(re.search(r"從第 (\d+) 字", search(docs, "社團"))[1])
    said = read(docs, "手冊.pdf", start=place)
    assert "〔第 4 頁〕\n社團在星期三。" in said and "遲到" not in said


def test_the_agent_reads_a_long_pdf_to_its_end(docs):  # noqa: F811
    lines = [f"第{one}行是一份很長的檔案。" for one in range(1500)]
    pages = ["\n".join(lines[one:one + 5]) for one in range(0, 1500, 5)]
    put(docs, "長.pdf", pdf(*pages))
    found, start = "", 1
    while start:
        said = read(docs, "長.pdf", start=start)
        assert len(said) <= 8000
        found += re.fullmatch(r"【[^\n]+】\n(.*)\n（[^\n]+）", said, re.DOTALL)[1]
        more = re.search(r"start=(\d+)", said)
        start = int(more[1]) if more else None
    marks = re.findall(r"〔第 (\d+) 頁〕\n", found)
    assert list(dict.fromkeys(marks)) == [str(one) for one in range(1, 301)]
    assert re.sub(r"\s", "", re.sub(r"〔第 \d+ 頁〕\n", "", found)) == "".join(lines)


# --- Word


def test_the_agent_finds_the_text_and_the_tables_of_a_word_file(docs):  # noqa: F811
    put(docs, "社團.docx", docx(p("上課遲", "到三次") + table(["社團", "時間"], ["桌遊社", "星期三"]) + p("最後一段")))
    said = search(docs, "遲到")
    assert "上課遲到三次" in said and files_in(said) == ["社團.docx"] and pages_in(said) == []
    assert "桌遊社 | 星期三\n" in search(docs, "桌遊社")   # one row is one line
    assert "上課遲到三次\n社團 | 時間\n桌遊社 | 星期三\n最後一段" in read(docs, "社團.docx") and "頁" not in read(docs, "社團.docx")


def test_only_the_text_and_the_tables_of_a_word_file_count(docs):  # noqa: F811
    run = "<w:r><w:t>{}</w:t></w:r>"
    box = f"<w:txbxContent>{p('文字方塊')}</w:txbxContent>"
    put(docs, "a.docx", docx(
        "<w:p>" + run.format("第一行") + "<w:r><w:br/><w:t>第二行</w:t><w:tab/><w:t>後面</w:t></w:r>"
        + f"<w:r><mc:AlternateContent><mc:Choice><w:drawing>{box}</w:drawing></mc:Choice><mc:Fallback><w:pict>{box}</w:pict>"
          "</mc:Fallback></mc:AlternateContent></w:r>"
        + "<w:del><w:r><w:delText>刪掉的</w:delText></w:r></w:del><w:moveFrom>" + run.format("搬走的") + "</w:moveFrom>"
        + "<w:r><w:instrText>PAGE</w:instrText></w:r></w:p>"
        + "<w:p>" + run.format("圖")
        + "<w:r><w:ruby><w:rt>" + run.format("ㄕㄨ") + "</w:rt><w:rubyBase>" + run.format("書") + "</w:rubyBase></w:ruby></w:r>"
        + run.format("館") + "</w:p>",
        more={"word/header1.xml": p("頁首"), "word/comments.xml": p("註解")}))
    said = read(docs, "a.docx")
    assert re.fullmatch(r"【[^\n]+】\n第一行\n第二行\t後面\n圖書館\n*（後面沒有了）", said)


@pytest.mark.parametrize("main", ["word/document2.xml", "/word/document.xml"])
def test_a_word_file_from_another_program_works(docs, main):  # noqa: F811
    """Word on the web gives the text another name."""
    put(docs, "a.DOCX", docx(p("上課遲到"), main=main))
    assert "上課遲到" in search(docs, "遲到")


# --- the files that nobody can use


def with_flag(content):
    """The .docx says that a password locks its parts."""
    made = bytearray(content)
    for mark, place in ((b"PK\x03\x04", 6), (b"PK\x01\x02", 8)):
        at = made.find(mark)
        while at >= 0:
            made[at + place] |= 1
            at = made.find(mark, at + 1)
    return bytes(made)


OLE = bytes.fromhex("D0CF11E0A1B11AE1")
BOMB = '<!DOCTYPE d [<!ENTITY a "aaaaaaaaaa"><!ENTITY b "&a;&a;&a;&a;&a;&a;">]>'
KEY = "-----BEGIN PRIVATE KEY-----"
BROKEN = {
    "a scan": ("a.pdf", lambda: pdf("", ""), "SCAN"),
    "a PDF with a password": ("a.pdf", lambda: locked_pdf("遲到", password="secret"), "PASSWORD"),
    "a broken PDF": ("a.pdf", lambda: b"%PDF-1.7\nbroken", "CANNOT_OPEN"),
    "no PDF": ("a.pdf", lambda: b"hello", "CANNOT_OPEN"),
    "a long PDF": ("a.pdf", lambda: pdf(*["\n".join(["字" * 1000] * 101)] * 3), "TOO_LONG"),
    "a PDF with a key": ("a.pdf", lambda: pdf(KEY), "SECRET"),
    "a Word file with a password": ("a.docx", lambda: OLE + "EncryptedPackage".encode("utf-16-le"), "PASSWORD"),
    "a locked zip file": ("a.docx", lambda: with_flag(docx(p("遲到"))), "PASSWORD"),
    "an old Word file": ("a.docx", lambda: OLE + b"WordDocument", "CANNOT_OPEN"),
    "a broken Word file": ("a.docx", lambda: docx(p("遲到"))[:200], "CANNOT_OPEN"),
    "a zip file that is no Word file": ("a.docx", lambda: docx(p("遲到"), main="other.txt").replace(b"other.txt", b"wrong.txt", 1), "CANNOT_OPEN"),
    "broken XML": ("a.docx", lambda: docx("<w:p>"), "CANNOT_OPEN"),
    "XML with entities": ("a.docx", lambda: docx(p("&b;"), before=BOMB), "CANNOT_OPEN"),
    "a Word file without text": ("a.docx", lambda: docx(p("")), "NO_TEXT"),
    "a long Word file": ("a.docx", lambda: docx(p("字" * 300_001)), "TOO_LONG"),
    "a large Word file": ("a.docx", lambda: docx("<w:p>" + " " * (51 * 1024 * 1024) + "</w:p>"), "UNPACKED"),
    "a Word file with a key": ("a.docx", lambda: docx(p(KEY)), "SECRET"),
}


@pytest.mark.parametrize("which", BROKEN)
def test_a_broken_file_has_a_reason_and_the_others_work(docs, which):  # noqa: F811
    name, make, reason = BROKEN[which]
    put(docs, name, make())
    put(docs)
    assert problems(docs) == {name: getattr(peas_docs, reason)}
    assert re.search(r"[\u4e00-\u9fff]", problems(docs)[name])
    assert docs.say("你好") == [{"delta": "你說："}, {"delta": "你好"}, {"done": True}]
    assert getattr(peas_docs, reason) in read(docs, name)
    assert "打掃" in search(docs, "遲到")


@pytest.mark.parametrize("name, make", [
    ("a.pdf", lambda: locked_pdf("上課遲到", password="")), ("a.PDF", lambda: pdf("", "上課遲到")),
    ("a.docx", lambda: docx(p("上課遲到"), how=zipfile.ZIP_STORED)), ("a.docx", lambda: docx(p("上課遲到" + "字" * 299_990)))],
    ids=["only a change needs a password", "one page is a scan", "not packed", "almost too long"])
def test_a_similar_file_works(docs, name, make):  # noqa: F811
    put(docs, name, make())
    assert problems(docs) == {} and "上課遲到" in search(docs, "遲到")


# --- the other process


@pytest.fixture
def reader(tmp_path, monkeypatch):
    """Each start of the reader writes its number into starts.txt. do(): what it does then."""
    folder = tmp_path / "site"
    folder.mkdir()
    notes = folder / "starts.txt"

    class Reader:
        def do(self, code=""):
            (folder / "sitecustomize.py").write_text(
                "import os, sys\n"
                "if 'shell.peas_docs_files' in sys.orig_argv:\n"
                f"    with open({str(notes)!r}, 'a') as file: file.write(f'{{os.getpid()}}\\n')\n"
                f"    {code or 'pass'}\n", encoding="utf-8")

        def starts(self):
            return [int(line) for line in notes.read_text().split()] if notes.exists() else []
    made = Reader()
    made.do()
    monkeypatch.setenv("PYTHONPATH", str(folder))
    return made


def restart(monkeypatch):
    """What VCStage only remembers is gone."""
    for name in ("_locks", "_silent", "_for_now"):
        monkeypatch.setattr(peas_docs_store, name, {})


def stored(project):
    folder = project.root / ".vcstage" / "peas-docs"
    return sorted(folder.iterdir()) if folder.exists() else []


def test_a_slow_file_is_stopped_and_has_a_reason(docs, reader, monkeypatch):  # noqa: F811
    monkeypatch.setattr(peas_docs_store, "SECONDS", 2)
    reader.do("import time; time.sleep(600)")
    put(docs, "慢.pdf", pdf("遲到"))
    put(docs)
    assert problems(docs) == {"慢.pdf": peas_docs.TOO_SLOW} and "60 秒" in peas_docs.TOO_SLOW
    [number] = reader.starts()
    until(lambda: not is_running(number), "the reader still runs")
    assert "打掃" in search(docs, "遲到")
    assert len(reader.starts()) == 1   # nobody waits for it again
    restart(monkeypatch)
    reader.do()
    assert problems(docs) == {}   # it gets a new chance


def test_a_reader_that_ends_in_the_middle_is_a_reason(docs, reader):  # noqa: F811
    reader.do("os._exit(3)")
    put(docs, "a.pdf", pdf("遲到"))
    put(docs)
    assert problems(docs) == {"a.pdf": peas_docs.CANNOT_OPEN} and "打掃" in search(docs, "遲到")


def test_the_same_content_is_read_only_one_time(docs, reader, monkeypatch):  # noqa: F811
    file = put(docs, "a.pdf", pdf("上課遲到"))
    put(docs, "scan.pdf", pdf(""))
    for _ in range(2):
        assert "上課遲到" in search(docs, "遲到")
        assert problems(docs) == {"scan.pdf": peas_docs.SCAN}
    assert len(reader.starts()) == 2
    restart(monkeypatch)
    assert "上課遲到" in search(docs, "遲到") and len(reader.starts()) == 2
    file.rename(file.with_name("b.pdf"))
    assert files_in(search(docs, "遲到")) == ["b.pdf"] and len(reader.starts()) == 2
    put(docs, "b.pdf", pdf("上課早退"))
    assert "上課早退" in search(docs, "早退") and len(reader.starts()) == 3


def test_the_stored_text_goes_away_with_the_file(docs):  # noqa: F811
    file = put(docs, "a.pdf", pdf("上課遲到"))
    put(docs, "b.docx", docx(p("早退")))
    search(docs, "遲到")
    assert len(stored(docs)) == 2
    file.unlink()
    search(docs, "早退")
    [left] = stored(docs)
    assert "早退" in json.loads(left.read_text(encoding="utf-8"))["pages"][0]
    shutil.rmtree(docs.root / ".peas" / "docs")
    docs.say("你好")
    assert stored(docs) == []


@pytest.mark.parametrize("damage", ["", "{", "[]", '{"pages": [1]}', '{"reason": "x"}'])
def test_a_damaged_stored_text_is_made_again(docs, damage):  # noqa: F811
    put(docs, "a.pdf", pdf("上課遲到"))
    search(docs, "遲到")
    stored(docs)[0].write_text(damage, encoding="utf-8")
    assert "上課遲到" in search(docs, "遲到")


def test_without_pypdf_only_the_pdf_does_not_work(docs, reader, monkeypatch):  # noqa: F811
    reader.do("sys.modules['pypdf'] = None")
    put(docs)
    put(docs, "a.pdf", pdf("遲到"))
    put(docs, "b.docx", docx(p("早退")))
    put(docs, "c.md", "曠課")
    assert problems(docs) == {"a.pdf": peas_docs.NO_PYPDF} and "uv run app" in peas_docs.NO_PYPDF
    assert "早退" in search(docs, "早退") and "曠課" in search(docs, "曠課") and "打掃" in search(docs, "遲到")
    restart(monkeypatch)
    reader.do()   # the student has it now
    assert problems(docs) == {}


def test_without_pypdf_vcstage_opens():
    code = "import sys; sys.modules['pypdf'] = None; from shell import server; print('open')"
    done = subprocess.run([sys.executable, "-c", code], cwd=REPO, capture_output=True, text=True)
    assert done.stdout.strip() == "open", done.stderr


# --- git


def test_git_does_not_change_the_files(tmp_path):
    def git(*words):
        subprocess.run(["git", "-c", "core.autocrlf=true", "-c", "user.name=a", "-c", "user.email=a@example.com", *words],
                       cwd=tmp_path, check=True, capture_output=True)
    files = {"a.pdf": pdf("遲到"), "b.docx": b"only\ntext\n", "c.pdf": b"one\r\ntwo\r\n", "d.txt": b"only\ntext\n"}
    assert b"\0" not in files["a.pdf"]
    git("init", "-q")
    shutil.copy(REPO / ".gitattributes", tmp_path)
    for name, content in files.items():
        (tmp_path / name).write_bytes(content)
    git("add", ".")
    git("commit", "-qm", "a")
    for name in files:
        (tmp_path / name).unlink()
    git("checkout", "--", ".")
    after = {name: (tmp_path / name).read_bytes() for name in files}
    assert after == {**files, "d.txt": b"only\r\ntext\r\n"}   # the text file shows that git would change them
