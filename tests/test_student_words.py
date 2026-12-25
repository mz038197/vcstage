"""What a student reads never says 「App」 or 「預設 agent」, and the stage never gets the name of another agent
(docs/design/make-agent.md, sections 1 and 17.2). The files are read as text; comments and docstrings do not count."""

import ast
import json
import re
from pathlib import Path

import pytest
from clients import another_computer, this_computer
from window_project import folder, platform, project  # noqa: F401 (fixtures)

from shell import agent_files, server
from shell.page_hint import PageHint

REPO = Path(__file__).resolve().parent.parent
WRONG = re.compile(r"(?<![A-Za-z_])A(?:pp|PP)s?(?![A-Za-z_])|預設\s*(?:的\s*)?[Aa]gent")
CHINESE = re.compile(r"[\u4e00-\u9fff]")
COMMENT = {".js": r"/\*.*?\*/|(?<![:\"'`\w])//[^\n]*", ".css": r"/\*.*?\*/", ".html": r"<!--.*?-->|/\*.*?\*/|(?<![:\"'`\w])//[^\n]*"}


def in_browser_file(path):
    """The lines with Chinese, without the comments."""
    text = re.sub(COMMENT[path.suffix], "", path.read_text(encoding="utf-8"), flags=re.DOTALL)
    return [line for line in text.splitlines() if CHINESE.search(line)]


def in_program(source):
    """The strings with Chinese, also the parts of an f-string (ast gives each part), without the docstrings."""
    tree = ast.parse(source)
    docs = {id(node.body[0].value) for node in ast.walk(tree)
            if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))
            and node.body and isinstance(node.body[0], ast.Expr)}
    return [node.value for node in ast.walk(tree) if isinstance(node, ast.Constant) and isinstance(node.value, str)
            and id(node) not in docs and CHINESE.search(node.value)]


def wrong(lines):
    return [line.strip() for line in lines if WRONG.search(line)]


BROWSER = [path for place in ("shell/static", "stage") for path in sorted((REPO / place).rglob("*"))
           if path.suffix in COMMENT and "vendor" not in path.parts]


@pytest.mark.parametrize("path", BROWSER, ids=lambda path: path.relative_to(REPO).as_posix())
def test_the_screen_does_not_say_app(path):
    assert wrong(in_browser_file(path)) == []


@pytest.mark.parametrize("path", sorted((REPO / "shell").glob("*.py")), ids=lambda path: path.name)
def test_the_messages_do_not_say_app(path):
    assert wrong(in_program(path.read_text(encoding="utf-8"))) == []


def test_the_documents_of_the_student_do_not_say_app():
    setup = (REPO / "SETUP.md").read_text(encoding="utf-8")
    assert setup.count("\n## 給老師") == 1
    for text in (setup.split("\n## 給老師")[0], (REPO / "agents" / "README.md").read_text(encoding="utf-8"),
                 (REPO / ".env.example").read_text(encoding="utf-8")):
        assert wrong(text.splitlines()) == []


def test_the_student_does_not_read_what_only_the_teacher_needs():
    """The prices, and the models that the teacher opens in the router."""
    students = (REPO / "SETUP.md").read_text(encoding="utf-8").split("\n## 給老師")[0]
    assert re.findall(r"US\$|openai@|\brouter\b", students) == []


def test_the_check_finds_the_word_and_only_the_word():
    program = '"""App 的說明"""\ndef f(x):\n    "找不到 App"\n    return f"找不到 App {x}"\n'
    assert wrong(in_program(program)) == ["找不到 App"]
    assert wrong(["這個 App 不見了", "選一個預設 agent"]) and not wrong(["application 可以用", "執行 uv run app", "預設的顏色"])


# --- the stage


ASKED, OTHERS = "海盜店長", ("出題老師", "quiz_teacher", "說書人", "story_teller")


def stage_gets(name, browser):
    body = {"question": "推薦一個點心", **({"agent": name} if name else {})}
    return browser.post("/api/agent/ask", json=body)


@pytest.mark.parametrize("case", ["not in the list", "not made yet", "gone", "no access", "no name", "answer"])
def test_the_stage_does_not_get_the_name_of_another_agent(project, platform, monkeypatch, case):  # noqa: F811
    monkeypatch.setattr(server, "PAGE_HINT", PageHint())
    monkeypatch.setattr(server, "STAGE", project.root / "stage")
    agents = [{"name": "出題老師", "purpose": "", "app_id": 81, "app_name": "quiz_teacher"},
              {"name": "說書人", "purpose": "", "app_id": None, "app_name": "story_teller"}]
    if case in ("gone", "no access", "answer"):
        platform.apps[90] = {"id": 90, "name": "pirate"}
        agents.append({"name": ASKED, "purpose": "", "app_id": 90, "app_name": "pirate"})
    if case in ("gone", "no access"):
        platform.failures["create"] = (404 if case == "gone" else 403, {"detail": "secret of quiz_teacher"})
    if case == "not made yet":
        agent_files.create(project.root, agent_files.Settings(ASKED, "推薦點心", "你是一位海盜。"))
    (project.root / "agents.json").write_text(
        json.dumps({"space_id": 2, "default": "", "agents": agents}), encoding="utf-8")

    for browser, may_ask in ((this_computer(), True), (another_computer(), False)):
        answer = stage_gets(None if case == "no name" else ASKED, browser)
        assert (answer.status_code == 200) == (case == "answer" and may_ask), answer.text
        text = json.dumps(answer.json(), ensure_ascii=False)
        assert not [name for name in OTHERS if name in text] and not WRONG.search(text) and "secret" not in text
