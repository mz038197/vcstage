"""Which page asks which agent (docs/design/make-agent.md, sections 10.1 to 10.3)."""

import json
from pathlib import Path

import pytest
from clients import another_computer, this_computer
from fake_platform import FakePlatform

from shell import agent_files, server
from shell.agent_files import Settings
from shell.page_agents import LARGEST, PageAgents

PIRATE = {"name": "海盜店長", "purpose": "用海盜的口氣聊天", "app_id": 76, "app_name": "pirate"}
TEACHER = {"name": "出題老師", "purpose": "出選擇題", "app_id": 81, "app_name": "quiz"}


class Stage:
    """A project with a stage/ folder. page() and file() write files; found() reads them as VCStage does."""

    def __init__(self, root):
        self.root, self.folder, self.agents = root, root / "stage", PageAgents()
        self.folder.mkdir()

    def file(self, name, text):
        path = self.folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def page(self, name, program="", head=""):
        return self.file(name, f"<!doctype html><title>x</title>{head}<script>{program}</script>")

    def menu(self, **titles):
        self.file("pages.json", json.dumps([{"title": title, "file": f"{file}.html"} for file, title in titles.items()]))

    def list(self, *agents, default=""):
        server.AGENTS_FILE.write_text(json.dumps({"space_id": 2, "default": default, "agents": agents},
                                                 ensure_ascii=False), encoding="utf-8")

    def settings(self, file, name):
        path = self.root / "agents" / f"{file}.md"
        path.parent.mkdir(exist_ok=True)
        path.write_text(agent_files.as_text(Settings(name, "說故事", "你會說故事")), encoding="utf-8")

    def scan(self):
        return self.agents.scan(self.folder, server.stage_snapshot())

    def found(self):
        """(the names with their pages, the pages with no name, the pages that do not say it)"""
        found = self.scan()
        return ({name: [page.file for page in pages] for name, pages in found.names.items()},
                [page.file for page in found.unnamed], [one.page.file for one in found.unclear])


@pytest.fixture
def stage(tmp_path, monkeypatch):
    made = Stage(tmp_path)
    monkeypatch.setattr(server, "STAGE", made.folder)
    monkeypatch.setattr(server, "AGENTS_FILE", tmp_path / "agents.json")
    monkeypatch.setattr(server, "PAGE_AGENTS", PageAgents())
    for name, value in (("BASE_URL", "http://platform.test"), ("EMAIL", "student@example.com"), ("SPACE_ID", ""),
                        ("APP_ID", "")):
        monkeypatch.setenv(f"MITAC_{name}", value)
    platform = FakePlatform()
    monkeypatch.setattr(server.STATE, "client", platform.client())
    yield made
    platform.stop()


# --- how a page writes the question

NAMED = {
    "double quotes": 'agent.ask(q, { agent: "海盜店長" })',
    "single quotes": "agent.ask(q, {agent:'海盜店長'})",
    "backticks": "agent.ask(q, { agent: `海盜店長` })",
    "a quoted key": 'agent.ask(q, { "agent": "海盜店長", })',
    "more lines and comments": 'await agent\n  .ask(\n q, // the question\n { /* who */ agent: "海盜店長" }, )',
    "a question with brackets": 'agent.ask(`${a.map(x => `${x}, )`).join("}")} (`, { agent: "海盜店長" })',
    "escapes": r'agent.ask(q, { agent: "\u6d77盜\u{5e97}長" })',
    "spaces around the name": 'agent.ask(q, { agent: " 海盜店長 " })',
    "the last one counts": 'agent.ask(q, { ...more, agent: "別人", agent: "海盜店長" })',
    "inside a template": 'x = `<p>${await agent.ask(q, { agent: "海盜店長" })}</p>`',
    "after a regular expression": 'x.replace(/["\'`/]/g, ""); agent.ask(q, { agent: "海盜店長" })',
    "with images": 'agent.ask(q, { agent: "海盜店長", images: [file] })',
    "images before the name": 'agent.ask(q, { images: [...input.files].slice(0, 3), agent: "海盜店長" })',
    "images in a variable": 'agent.ask("", { agent: "海盜店長", images })',
    "after a division": 'a = b / 2; agent.ask(q, { agent: "海盜店長" }); c = d / 3',
    "optional chaining": 'agent?.ask?.(q, { agent: "海盜店長" })',
    "square brackets": 'agent["ask"](q, { agent: "海盜店長" })',
}
WITHOUT_NAME = {
    "one argument": "agent.ask(q)",
    "a comma in the question": "agent.ask([a, b].join(', '))",
    "empty options": "agent.ask(q, {})",
    "other options": "agent.ask(q, { wait: agentName, more: { agent: '海盜店長' } })",
    "undefined": "agent.ask(q, { agent: undefined })",
}
NOT_CLEAR = {
    "a variable": "agent.ask(q, { agent: who })",
    "a text with a variable": "agent.ask(q, { agent: `海盜${who}` })",
    "two texts": 'agent.ask(q, { agent: "海盜" + "店長" })',
    "the short form": "agent.ask(q, { agent })",
    "options in a variable": "agent.ask(q, options)",
    "options from more places": 'agent.ask(q, { agent: "海盜店長", ...options })',
    "spread arguments": "agent.ask(...all)",
    "a choice": 'agent.ask(q, big ? { agent: "甲" } : { agent: "乙" })',
    "more after the options": 'agent.ask(q, { agent: "甲" } && other)',
    "ask in a variable": "const ask = agent.ask; ask(q)",
    "ask as an argument": "useIt(agent.ask)",
    "ask taken out": "const { ask } = agent; ask(q)",
    "agent in a variable": "const helper = agent;\nhelper.ask(q)",
}


@pytest.mark.parametrize("program", NAMED.values(), ids=NAMED.keys())
def test_a_name_in_the_program(stage, program):
    stage.page("shop.html", program)
    assert stage.found() == ({"海盜店長": ["shop.html"]}, [], [])


@pytest.mark.parametrize("program", WITHOUT_NAME.values(), ids=WITHOUT_NAME.keys())
def test_no_name_in_the_program(stage, program):
    stage.page("shop.html", program)
    assert stage.found() == ({}, ["shop.html"], [])


@pytest.mark.parametrize("program", NOT_CLEAR.values(), ids=NOT_CLEAR.keys())
def test_the_program_does_not_say_who(stage, program):
    stage.page("shop.html", program)
    assert stage.found() == ({}, [], ["shop.html"])


NOTHING = {
    "a line comment": '// agent.ask(q, { agent: "海盜店長" })',
    "a block comment": '/* agent.ask(q)\n agent.ask(q, { agent: "海盜店長" }) */',
    "a text": """x = 'agent.ask(q, { agent: "海盜店長" })'""",
    "a template": 'x = `agent.ask(q, { agent: "海盜店長" })`',
    "another agent": 'const agents = []; my_agent.ask(q); for (const agent of agents) show(agent.name)',
    "a variable with the same name": 'for (const agent of agents) { const shown = agent; add(shown) }',
    "no program": "",
}


@pytest.mark.parametrize("program", NOTHING.values(), ids=NOTHING.keys())
def test_an_example_in_a_comment_or_a_text_does_not_count(stage, program):
    stage.page("shop.html", program)
    assert stage.found() == ({}, [], [])


def test_only_the_programs_of_the_html_count(stage):
    stage.file("shop.html", """<!-- <script>agent.ask(q, {agent: "註解"})</script> -->
        <p>agent.ask(q, {agent: "文字"})</p>
        <script type="application/json">{"x": "agent.ask(q, {agent: '資料'})"}</script>
        <script type="text/plain">agent.ask(q, {agent: "範例"})</script>
        <button onclick="agent.ask('嗨', {agent: &quot;按鈕&quot;})">問</button>
        <script type="module">agent.ask(q, {agent: "模組"})</script>""")
    assert stage.found()[0] == {"按鈕": ["shop.html"], "模組": ["shop.html"]}


def test_one_page_can_ask_more_agents_in_more_ways(stage):
    stage.page("shop.html", 'agent.ask(q, {agent: "甲"}); agent.ask(q, {agent: "甲"}); agent.ask(q, {agent: "乙"});'
                            "agent.ask(q); agent.ask(q, {agent: who})")
    assert stage.found() == ({"甲": ["shop.html"], "乙": ["shop.html"]}, ["shop.html"], ["shop.html"])


# --- files that a page loads

ASK_PIRATE = 'const ask = q => agent.ask(q, { agent: "海盜店長" })'


def test_a_shared_file_counts_for_each_page_that_loads_it(stage):
    stage.file("js/shop.js", ASK_PIRATE)
    stage.page("a.html", head='<script src="js/shop.js?v=2"></script>')
    stage.page("more/b.html", head='<script src="../js/shop.js"></script>')
    stage.page("c.html", head='<script src="/stage/js/shop.js"></script>')
    stage.page("d.html", head='<script src="https://example.com/js/shop.js"></script>')
    assert stage.found()[0] == {"海盜店長": ["a.html", "c.html", "more/b.html"]}


def test_a_loaded_file_can_load_more_files(stage):
    stage.page("a.html", 'import { go } from "./js/one.js"')
    stage.page("b.html", 'button.onclick = () => import("./js/two.mjs")')
    stage.file("js/one.js", 'import "./two.mjs"')
    stage.file("js/two.mjs", 'export * from "./three.js"; import "./one.js"')   # a circle
    stage.file("js/three.js", ASK_PIRATE)
    assert stage.found()[0] == {"海盜店長": ["a.html", "b.html"]}


def test_a_file_that_no_page_loads_gives_its_file_name(stage):
    stage.file("old.js", ASK_PIRATE)
    found = stage.scan()
    assert (found.names, found.unloaded) == ({}, {"海盜店長": ("old.js",)})


def test_the_files_of_the_template_do_not_count(stage):
    for name in ("agent.js", "ai.js", "db.js", "db/tool.js", "db/page.html"):
        stage.file(name, "agent.ask(q)" if name.endswith(".js") else "<script>agent.ask(q)</script>")
    stage.page("shop.html", head='<script src="agent.js"></script><script src="ai.js"></script><script src="db.js"></script>')
    assert stage.found() == ({}, [], [])


# --- changes, and files with a problem


def test_a_new_name_of_the_file_and_a_deleted_page(stage):
    page = stage.page("shop.html", ASK_PIRATE)
    stage.page("menu.html", ASK_PIRATE)
    assert stage.found()[0] == {"海盜店長": ["menu.html", "shop.html"]}
    page.rename(stage.folder / "store.html")
    assert stage.found()[0] == {"海盜店長": ["menu.html", "store.html"]}
    (stage.folder / "menu.html").unlink()
    assert stage.found()[0] == {"海盜店長": ["store.html"]}
    stage.page("store.html", "// 不問了")
    assert stage.found()[0] == {}


def test_a_file_that_did_not_change_is_not_read_again(stage, monkeypatch):
    stage.page("shop.html", ASK_PIRATE)
    stage.scan()
    read, real = [], Path.read_bytes
    monkeypatch.setattr(Path, "read_bytes", lambda path: read.append(path.name) or real(path))
    stage.page("menu.html", ASK_PIRATE)
    assert stage.found()[0] == {"海盜店長": ["menu.html", "shop.html"]}
    assert "menu.html" in read and "shop.html" not in read


@pytest.mark.parametrize("html", [
    '<div <p <![if x]><script>agent.ask(q, {agent: "海盜店長"})</script></b><a href="',
    '<!doctype <<>><script>agent.ask(q, {agent: "海盜店長"})</script><script>agent.ask(q, {agent: "沒有結尾"',
    '<script>agent.ask(q, {agent: "海盜店長"}); }}} ` ${ "</script><p title=\'>',
])
def test_broken_html_does_not_stop_the_scan(stage, html):
    stage.file("bad.html", html)
    stage.page("good.html", ASK_PIRATE)
    assert stage.found()[0]["海盜店長"] == ["bad.html", "good.html"]


def test_a_file_over_1_mb_is_named_and_does_not_stop_the_others(stage):
    big, fits = ('agent.ask(q, {agent: "%s"})//' % name for name in ("big", "fits"))
    stage.file("big.js", big + "x" * (LARGEST + 1 - len(big)))
    stage.file("fits.js", fits + "x" * (LARGEST - len(fits)))
    stage.page("shop.html", ASK_PIRATE, head='<script src="big.js"></script><script src="fits.js"></script>')
    found = stage.scan()
    assert (found.unreadable, sorted(found.names)) == (("big.js",), ["fits", "海盜店長"])


def test_a_file_that_nobody_can_read_is_named_and_read_again_later(stage, monkeypatch):
    stage.page("shop.html", ASK_PIRATE)
    locked = stage.page("locked.html", ASK_PIRATE)
    real = Path.read_bytes

    def read(path):
        if path == locked:
            raise PermissionError(13, "in use")
        return real(path)
    with monkeypatch.context() as patch:
        patch.setattr(Path, "read_bytes", read)
        assert stage.scan().unreadable == ("locked.html",)
        assert stage.found()[0] == {"海盜店長": ["shop.html"]}
    assert stage.found()[0] == {"海盜店長": ["locked.html", "shop.html"]}


def test_the_pages_have_the_titles_and_the_order_of_the_menu(stage):
    for name in ("a", "b", "c"):
        stage.page(f"{name}.html", ASK_PIRATE)
    stage.menu(c="點心店", b="菜單")
    pages = stage.scan().names["海盜店長"]
    assert [(page.file, page.title) for page in pages] == [("c.html", "點心店"), ("b.html", "菜單"), ("a.html", "a.html")]
    stage.file("pages.json", "[{]")
    assert [page.title for page in stage.scan().names["海盜店長"]] == ["a.html", "b.html", "c.html"]


# --- the list in step 2


def listed(check=False):
    answer = this_computer().get("/api/project-agents" + ("/check" if check else ""))
    assert answer.status_code == 200, answer.text
    return answer.json()


def titles(pages):
    return [page["title"] for page in pages]


def used(agent):
    return any(agent[field] for field in ("pages", "unnamed_pages", "maybe_pages", "unloaded_files"))


def test_the_list_says_the_pages_and_they_do_not_change_the_order(stage):
    stage.list(TEACHER, PIRATE)
    stage.page("shop.html", ASK_PIRATE)
    stage.page("menu.html", ASK_PIRATE)
    stage.menu(shop="<b>點心店</b>", menu="菜單")
    before = server.AGENTS_FILE.read_bytes()
    for check in (False, True):
        pirate, teacher = listed(check)["agents"]
        assert (pirate["name"], used(pirate)) == ("海盜店長", True)
        assert pirate["pages"] == [{"file": "shop.html", "title": "<b>點心店</b>"}, {"file": "menu.html", "title": "菜單"}]
        assert (teacher["name"], used(teacher), teacher["pages"]) == ("出題老師", False, [])
    (stage.folder / "shop.html").unlink()
    (stage.folder / "menu.html").unlink()
    assert not any(used(agent) for agent in listed()["agents"])
    assert server.AGENTS_FILE.read_bytes() == before


def test_a_name_that_nobody_connected_has_its_own_row(stage):
    stage.page("shop.html", ASK_PIRATE)
    for agents in (None, [TEACHER]):   # also before the project has a 名單
        if agents:
            stage.list(*agents)
        row = listed()["agents"][0]
        assert (row["name"], row["state"], row["file"], row["can_chat"]) == ("海盜店長", "not_connected", None, False)
        assert titles(row["pages"]) == ["shop.html"] and "還沒有接上" in row["text"]


def test_a_name_with_an_agent_file_shows_the_state_of_the_file(stage):
    stage.settings("story", "故事姐姐")
    stage.list(PIRATE)
    stage.page("tale.html", 'agent.ask(q, {agent: "故事姐姐"})')
    story, pirate = listed()["agents"]
    assert (story["file"], story["state"], titles(story["pages"])) == ("story", "not_sent", ["tale.html"])
    assert not used(pirate)


def test_the_name_in_the_list_counts_before_the_name_in_a_file(stage):
    stage.settings("pirate", "海盜店長")   # not made yet, and the 名單 has another agent with this name
    stage.list(PIRATE)
    stage.page("shop.html", ASK_PIRATE)
    assert [(row["file"], used(row), row["listed"]) for row in listed()["agents"]] == [
        ("pirate", False, False), (None, True, True)]   # 改問別人 offers only the ones in the 名單


def test_a_page_with_a_variable_can_be_a_page_of_the_agent(stage):
    stage.list(PIRATE, TEACHER)
    stage.page("order.html", 'const who = "海盜店長"; agent.ask(q, { agent: who })')
    stage.menu(order="訂單")
    answer = listed()
    pirate, teacher = answer["agents"]
    assert (titles(pirate["maybe_pages"]), pirate["pages"], used(pirate)) == (["訂單"], [], True)
    assert not used(teacher)
    unclear = answer["pages"]["unclear"]
    assert titles(unclear["pages"]) == ["訂單"]
    assert unclear["say"] == ('請看 order.html 要問的 agent。固定的角色直接寫出名字，例如 agent.ask(問題, { agent: "海盜店長" })，不要用變數。'
                              '從 agent.list() 來的名字不用改。')


def test_the_sentence_names_the_file_with_the_program(stage):
    stage.file("shop.js", "agent.ask(q, options)")
    stage.page("order.html", head='<script src="shop.js"></script>')
    assert "請看 shop.js 要問的" in listed()["pages"]["unclear"]["say"]


@pytest.mark.parametrize("program", ["agent.list()", "agent?.list()", 'agent["list"]()'])
def test_a_page_that_takes_the_names_from_the_list_does_not_have_to_write_them(stage, program):
    stage.list(PIRATE)
    stage.file("map.js", f"const all = await {program}; agent.ask(q, {{ agent: all[0].name }})")
    stage.page("map.html", head='<script src="map.js"></script>')
    assert stage.found() == ({}, [], ["map.html"])   # the windows still say that nobody can see whom it asks
    assert listed()["pages"]["unclear"] is None
    stage.page("order.html", "agent.ask(q, { agent: who })")
    unclear = listed()["pages"]["unclear"]
    assert [page["file"] for page in unclear["pages"]] == ["order.html"]
    assert "order.html" in unclear["say"] and "map" not in unclear["say"]


def test_a_page_that_gets_a_name_of_the_list_from_another_page_is_not_told_to_write_it(stage):
    stage.page("map.html", "const all = await agent.list(); link.href = `talk.html?who=${all[0].name}`")
    stage.page("talk.html", 'agent.ask(q, { agent: new URLSearchParams(location.search).get("who") })')
    unclear = listed()["pages"]["unclear"]
    assert [page["file"] for page in unclear["pages"]] == ["talk.html"]
    assert unclear["say"].endswith("從 agent.list() 來的名字不用改。")


@pytest.mark.parametrize("program", ["// agent.list()", '"agent.list()"', "agents.list()", "agent.listen()"])
def test_what_is_not_the_list_leaves_the_reminder(stage, program):
    stage.page("order.html", f"{program}\nagent.ask(q, {{ agent: who }})")
    assert [page["file"] for page in listed()["pages"]["unclear"]["pages"]] == ["order.html"]


def test_a_file_that_no_page_loads_counts_as_used_but_not_as_a_page(stage):
    stage.list(PIRATE)
    stage.file("old.js", ASK_PIRATE)
    [pirate] = listed()["agents"]
    assert (used(pirate), pirate["pages"], pirate["unloaded_files"]) == (True, [], ["old.js"])


def test_the_files_that_vcstage_did_not_read_are_named(stage):
    stage.file("big.js", "x" * (LARGEST + 1))
    assert listed()["pages"]["unreadable"] == ["big.js"]


# --- the pages without a name


def choose(name, computer=this_computer):
    return computer().post("/api/project-agents/unnamed", json={"name": name})


def test_a_page_without_a_name_belongs_to_the_default(stage):
    stage.list(TEACHER, PIRATE, default="海盜店長")
    stage.page("example.html", "agent.ask(q)")
    answer = listed()
    pirate, teacher = answer["agents"]
    assert (titles(pirate["unnamed_pages"]), pirate["pages"], used(pirate)) == (["example.html"], [], True)
    assert (teacher["unnamed_pages"], used(teacher)) == ([], False)
    assert answer["pages"]["unnamed"] == {"pages": [{"file": "example.html", "title": "example.html"}],
                                         "default": "海盜店長"}


def test_nobody_asks_about_the_default_without_such_a_page_or_without_an_agent(stage):
    stage.list(PIRATE)
    assert listed()["pages"]["unnamed"] is None
    stage.page("example.html", "agent.ask(q)")
    assert listed()["pages"]["unnamed"]["default"] == ""
    stage.list()
    assert listed()["pages"]["unnamed"] is None
    server.AGENTS_FILE.unlink()
    assert listed()["pages"]["unnamed"] is None


def test_the_student_chooses_who_the_pages_without_a_name_ask(stage):
    stage.list({**TEACHER, "color": "red"}, PIRATE, default="海盜店長")
    before = json.loads(server.AGENTS_FILE.read_text(encoding="utf-8"))
    assert choose("出題老師").json() == {"ok": True}
    assert json.loads(server.AGENTS_FILE.read_text(encoding="utf-8")) == {**before, "default": "出題老師"}


def test_a_choice_that_does_not_work_changes_nothing(stage, monkeypatch):
    assert choose("海盜店長").status_code == 404   # no 名單 at all
    assert not server.AGENTS_FILE.exists()
    stage.list(PIRATE, {**TEACHER, "app_id": None}, default="海盜店長")
    before = server.AGENTS_FILE.read_bytes()
    assert (choose("沒有這個").status_code, choose("沒有這個").json()["code"]) == (404, "no_such_agent")
    assert choose("").status_code == 404
    assert (choose("出題老師").status_code, choose("出題老師").json()["code"]) == (409, "not_connected")
    assert choose("海盜店長", another_computer).json()["code"] == "not_this_computer"
    monkeypatch.setattr(server.STATE, "client", None)
    assert choose("海盜店長").status_code == 401
    assert server.AGENTS_FILE.read_bytes() == before


def test_a_broken_list_stays_as_it_is(stage):
    server.AGENTS_FILE.write_text("{", encoding="utf-8")
    assert choose("海盜店長").status_code == 400
    assert server.AGENTS_FILE.read_text(encoding="utf-8") == "{"
    assert listed()["pages"] is None
