"""The tools of vans-mcp of a PEAS agent (docs/adr/0014): the student ticks them one by one, and they run without a question. The
tests go through the HTTP entries of VCStage and the 確認視窗. vans-mcp is a fake one on a local port (fake_vans_mcp.py), and
fake_peas.py calls it."""

import json

import pytest
from fake_router import KEY, router  # noqa: F401 (a fixture)
from fake_router_oauth import LINKED_KEY
from fake_vans_mcp import FakeVansMcp
from peas_project import peas  # noqa: F401 (a fixture)
from test_agent_list import project  # noqa: F401 (a fixture)
from test_agent_source import CAPTAIN, classroom, real, words  # noqa: F401 (fixtures)
from window_project import Project

from shell import peas_tools, router_link, server

SERVER = "vans-mcp"
SEARCH = ["use", SERVER, "web_search", {"queries": ["鯨魚"]}]
NOT_HERE = ["read_file", "write_file", "list_files", "bash", "local_status", "list_my_tools", "use_my_tool"]   # vans-mcp has these too


@pytest.fixture
def vans(peas, monkeypatch):  # noqa: F811
    fake = FakeVansMcp()
    monkeypatch.setattr(peas_tools, "VANS_MCP_URL", fake.url)
    peas.script(搜尋=[SEARCH])
    fake.answers["web_search"] = '{"results": [{"title": "藍鯨"}]}'
    yield fake
    fake.close()


@pytest.fixture
def window(peas, monkeypatch):  # noqa: F811
    for name in ("agents", "peas_agents", "commands", "agent_window"):
        monkeypatch.setattr(server.STATE, name, None)
    port = server.start_agent_window(8790)
    assert port, server.STATE.agent_window_problem
    yield Project(peas.root, port)
    port.stop()


def group(window, file="captain"):
    return next(one for one in window.plan("agent", file)["agent"]["tools"]["groups"] if one["name"] == SERVER)


def ticked(window, file="captain"):
    return [one["id"] for one in group(window, file)["ticks"] if one["on"]]


def tick(window, file="captain", **names):
    return window.answer(window.plan("agent", file), "save", changes={"tools": names})


def choices(peas, file="captain"):  # noqa: F811
    return peas.root / "agents" / f"{file}.peas.json"


def write(peas, **found):  # noqa: F811
    choices(peas).write_text(json.dumps(found), encoding="utf-8")


# --- the ticks


def test_a_new_agent_has_none_and_a_ticked_one_works_from_the_next_message(peas, vans, window):  # noqa: F811
    assert ticked(window) == [] and len(group(window)["ticks"]) > 10
    assert words(peas.say("搜尋")) == "沒有 web_search" and SERVER not in peas.starts()[-1]["mcp_servers"]
    assert tick(window, web_search=True)["ok"]
    assert (ticked(window), ticked(window, "cook")) == (["web_search"], [])
    assert "藍鯨" in words(peas.say("搜尋"))
    assert vans.calls == [("web_search", {"queries": ["鯨魚"]})] and vans.keys == {f"Bearer {LINKED_KEY}"}
    assert peas.starts()[-1]["mcp_servers"][SERVER]["tools"] == ["web_search"]
    assert tick(window, web_search=False)["ok"]
    assert words(peas.say("搜尋")) == "沒有 web_search" and LINKED_KEY not in str(peas.starts()[-1]["mcp_servers"])


def test_the_tools_of_the_other_groups_never_show_and_never_reach_the_agent(peas, vans, window):  # noqa: F811
    write(peas, vans_mcp=[*NOT_HERE, "web_search", "a_tool_of_tomorrow"], my_tools=False)
    ids = [one["id"] for one in group(window)["ticks"]]
    assert not set(ids) & {*NOT_HERE, "a_tool_of_tomorrow"} and ticked(window) == ["web_search"]
    peas.script(檔案=[["use", SERVER, "read_file", {"path": ".env"}]], 搜尋=[SEARCH])
    assert words(peas.say("檔案")) == "沒有 read_file"
    assert peas.starts()[-1]["mcp_servers"][SERVER]["tools"] == ["web_search"]
    assert "藍鯨" in words(peas.say("搜尋"))
    before = choices(peas).read_bytes()
    for name in NOT_HERE:
        assert not tick(window, **{name: True})["ok"] and choices(peas).read_bytes() == before


def test_the_ticks_are_in_git_next_to_the_agent_and_only_the_changed_ones_change(peas, vans, window):  # noqa: F811
    write(peas, model="a-model", vans_mcp=["web_fetch", "a_tool_of_tomorrow"])
    plan = window.plan("agent", "captain")
    write(peas, model="a-model", vans_mcp=["web_fetch", "a_tool_of_tomorrow", "notion_read_page"])   # somebody else, while the window is open
    changes = {"tools": {"web_fetch": False, "gmail_send_email": True, "web_search": True, "my_tools": False}}
    assert window.answer(plan, "save", changes=changes)["ok"]
    found = json.loads(choices(peas).read_text(encoding="utf-8"))
    assert found == {"model": "a-model", "my_tools": False,
                     "vans_mcp": ["a_tool_of_tomorrow", "notion_read_page", "web_search", "gmail_send_email"]}


@pytest.mark.parametrize("bad", ["web_search", {"web_search": True}, [1], None])
def test_ticks_that_nobody_can_read_give_no_tools_and_stay_as_they_are(peas, vans, window, bad):  # noqa: F811
    write(peas, vans_mcp=bad)
    events = peas.say("搜尋")
    assert "agents/captain.peas.json" in events[0]["notice"] and words(events) == "沒有 web_search"
    shown = window.plan("agent", "captain")["agent"]["tools"]
    assert shown["groups"] is None and "agents/captain.peas.json" in shown["note"]
    assert not tick(window, web_search=True)["ok"]
    assert json.loads(choices(peas).read_text(encoding="utf-8")) == {"vans_mcp": bad}


def test_mail_discord_the_calendar_and_the_tasks_have_a_warning(peas, vans, window):  # noqa: F811
    warnings = {one["id"]: one["warning"] for one in group(window)["ticks"]}
    for start, word in {"gmail_": "寄信", "discord_": "Discord", "calendar_": "日曆", "tasks_": "待辦事項"}.items():
        found = [text for id, text in warnings.items() if id.startswith(start)]
        assert found and all(word in text for text in found)
    for id in ("gmail_send_email", "discord_send_message", "calendar_delete_event", "tasks_create_task"):
        assert "不會先問你" in warnings[id]
    assert all(warnings[id] is None for id in ("web_search", "web_fetch", "generate_image", "notion_read_page"))


def test_a_ticked_tool_runs_without_a_question(peas, vans, window):  # noqa: F811
    assert tick(window, gmail_send_email=True)["ok"]
    mail = {"to": "a@example.com", "subject": "嗨", "body": "", "confirm": True}
    peas.script(寄信=[["use", SERVER, "gmail_send_email", mail]])
    vans.answers["gmail_send_email"] = '{"sent": true}'
    assert words(peas.say("寄信")) == '{"sent": true}' and vans.calls == [("gmail_send_email", mail)]
    assert "confirm" in peas.starts()[-1]["instructions"]   # vans-mcp asks the agent for it, and the tick is the yes of the student
    assert tick(window, gmail_send_email=False)["ok"]
    peas.say("你好")
    assert "confirm" not in peas.starts()[-1]["instructions"]


# --- the linked key


def test_the_key_goes_only_through_stdin_and_only_to_vans_mcp(peas, vans, window, caplog, capfd):  # noqa: F811
    caplog.set_level("DEBUG")
    assert tick(window, web_search=True)["ok"]
    said = str([peas.say("搜尋"), peas.history("搜尋"), peas.status(), window.plan("agent", "captain")])
    [program] = peas.programs()
    assert LINKED_KEY not in said + str(program) + caplog.text + "".join(capfd.readouterr())
    files = [path for path in peas.root.rglob("*") if path.is_file() and path.suffix != ".lock"]   # nobody can read a lock
    assert [path.name for path in files if LINKED_KEY.encode() in path.read_bytes()] == ["router-link.json"]


@pytest.mark.parametrize("link", ["none", "expired"])
def test_without_a_link_the_student_goes_to_step_3_and_the_key_in_env_stays_out(peas, vans, window, link):  # noqa: F811
    assert tick(window, web_search=True)["ok"]
    assert "第 3 步" not in group(window)["note"]
    router_link.path(peas.root).unlink()
    if link == "expired":
        peas.link(seconds=-1)
    assert "第 3 步" in group(window)["note"] and ticked(window) == ["web_search"]
    assert "第 3 步" in peas.error("搜尋")["error"]
    assert vans.calls == [] and KEY not in str(peas.starts())


# --- when it does not work


def test_the_agent_answers_when_vans_mcp_does_not(peas, vans, window):  # noqa: F811
    assert tick(window, web_search=True)["ok"]
    peas.script(壞=[["no_server", SERVER, "連不上（ConnectError）"], ["text", "我還在"]])
    notice, answer, _done = peas.say("壞")
    assert all(one in notice["notice"] for one in ("「vans-mcp」", "連不上（ConnectError）", "第 3 步"))
    assert answer == {"delta": "我還在"}


def test_the_student_reads_which_ticked_tool_is_gone(peas, vans, window):  # noqa: F811
    assert tick(window, web_search=True, web_fetch=True)["ok"]
    peas.script(少=[["no_tools", SERVER, ["web_fetch"]], ["text", "我還在"]])
    notice, answer, _done = peas.say("少")
    assert "讀網頁" in notice["notice"] and "上網搜尋" not in notice["notice"] and answer == {"delta": "我還在"}


def test_a_closed_web_search_says_why(peas, vans, window):  # noqa: F811
    assert tick(window, web_search=True)["ok"]
    why = "這個課堂還沒有開放「網路搜尋與讀取」，請向老師詢問是否可以開啟。"
    vans.answers["web_search"] = vans.refusal("web_search_disabled", why)
    assert why in words(peas.say("搜尋"))   # the stand-in says what the agent gets
    assert "message" in peas.starts()[-1]["instructions"]


@pytest.mark.parametrize("tool, service", [("calendar_list_events", "google"), ("discord_list_channels", "discord")])
def test_the_student_gets_the_address_to_link_google_or_discord(peas, vans, window, tool, service):  # noqa: F811
    assert tick(window, **{tool: True})["ok"]
    url = f"{vans.origin}/connect/{service}/start?state=a.b-c"
    vans.answers[tool] = vans.refusal("not_connected", "Open connect_url in a browser", connect_url=url)
    peas.script(看=[["use", SERVER, tool, {}], ["use", SERVER, tool, {}]])
    events = peas.say("看")
    [notice] = [one for one in events if "notice" in one]   # one time for one answer
    assert notice["link"] == url and service in notice["notice"].lower()


@pytest.mark.parametrize("url", ["https://example.com/connect/google/start?state=a", "{origin}@example.com/connect/google/start",
                                 "{origin}/other", "javascript:alert(1)", 5, None])
def test_only_an_address_of_vans_mcp_becomes_a_link(peas, vans, window, url):  # noqa: F811
    assert tick(window, calendar_list_events=True)["ok"]
    url = url.format(origin=vans.origin) if isinstance(url, str) else url
    vans.answers["calendar_list_events"] = vans.refusal("not_connected", "…", connect_url=url)
    peas.script(看=[["use", SERVER, "calendar_list_events", {}]])
    assert "notice" not in str(peas.say("看"))


def test_the_practice_agent_of_the_mock_mode_shows_the_ticks_without_a_link(classroom, monkeypatch):  # noqa: F811
    classroom.write_agent("captain", CAPTAIN)
    classroom.choose("peas")
    shown = server.make_peas_agents().plan("agent", "captain")["agent"]["tools"]["groups"][1]
    assert shown["name"] == SERVER and "第 3 步" not in shown["note"]
