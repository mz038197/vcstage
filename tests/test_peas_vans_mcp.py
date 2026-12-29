"""The tools of vans-mcp of a PEAS agent (docs/adr/0014): the student ticks them one by one, and they run without a question. The
tests go through the HTTP entries of VCStage and the 確認視窗. vans-mcp is a fake one on a local port (fake_vans_mcp.py), and
fake_peas.py calls it."""

import json
import os
import threading
import time
from datetime import datetime, timedelta

import pytest
from clients import this_computer
from fake_router import KEY, router  # noqa: F401 (a fixture)
from fake_router_oauth import LINKED_KEY
from fake_vans_mcp import PNG, FakeVansMcp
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
    end = time.monotonic() + 6
    while time.monotonic() < end:
        left = [thread for thread in threading.enumerate()
                if thread.is_alive() and thread.name.endswith("(process_request_thread)")]
        if not left:
            break
        left[0].join(0.05)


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


def test_each_tool_has_its_english_name_and_a_chinese_text_that_is_enough_alone(peas, vans, window):  # noqa: F811
    ticks = group(window)["ticks"]
    assert [one["name"] for one in ticks] == [one["id"] for one in ticks]
    abouts = {one["id"]: one["about"] for one in ticks}
    assert all(0 < len(about) <= 30 for about in abouts.values())
    for start, word in {"notion_": "Notion", "calendar_": "日曆", "tasks_": "待辦", "discord_": "Discord", "gmail_": "Gmail"}.items():
        assert all(word in about for id, about in abouts.items() if id.startswith(start)), start   # the name does not help the student
    assert all("刪除" in abouts[id] for id in ("calendar_delete_event", "tasks_delete_task"))
    for word, ids in {"要老師開放": ["web_search", "web_fetch", "generate_image"],
                      "不是你的 Notion": ["notion_search_pages", "notion_read_page"]}.items():
        assert all(word in abouts[id] for id in ids)
    others = [one for one in window.plan("agent", "captain")["agent"]["tools"]["groups"] if one["name"] != SERVER]
    assert {one["id"]: one["about"] for each in others for one in each["ticks"]} == {
        "my_tools": "", "files": "只限這個專案", "commands": "不限於這個專案"}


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
    assert group(window)["note"] is None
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
    assert "「web_fetch」" in notice["notice"] and "web_search" not in notice["notice"] and answer == {"delta": "我還在"}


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
    shown = server.make_peas_agents().plan("agent", "captain")["agent"]["tools"]["groups"]
    [note] = [one["note"] for one in shown if one["name"] == SERVER]
    assert note is None


# --- the images


@pytest.fixture
def draws(peas, vans, window):  # noqa: F811
    assert tick(window, generate_image=True)["ok"]
    draw = ["use", SERVER, "generate_image", {"prompt": "鯨魚", "save_to_device": True, "device": "PC"}]
    peas.script(畫=[draw], 兩張=[draw, ["text", "\n"], draw])
    return vans


def images(peas):  # noqa: F811
    return sorted((peas.root / "stage").rglob("*.*"))


def test_an_image_goes_into_the_stage_and_the_agent_gets_its_address(peas, draws):  # noqa: F811
    draws.answers["generate_image"] = draws.image()
    said = words(peas.say("畫"))
    [image] = images(peas)
    assert image.parent == peas.root / "stage" / "images" and image.read_bytes() == PNG and image.suffix == ".png"
    assert f"stage/images/{image.name}" in said and "generated-images" not in said
    assert draws.calls == [("generate_image", {"prompt": "鯨魚"})]   # not through VansPod
    [(_path, headers)] = draws.asked
    assert LINKED_KEY not in str(headers) and "Authorization" not in headers


def test_two_images_of_one_answer_are_two_files(peas, draws):  # noqa: F811
    draws.answers["generate_image"] = [draws.image(PNG + b"1", "one"), draws.image(b"\xff\xd8\xff 2", "two")]
    said = words(peas.say("兩張"))
    assert {one.read_bytes() for one in images(peas)} == {PNG + b"1", b"\xff\xd8\xff 2"}
    assert {one.suffix for one in images(peas)} == {".png", ".jpg"} and all(one.name in said for one in images(peas))


def test_an_image_never_takes_the_place_of_a_file(peas, draws):  # noqa: F811
    folder = peas.root / "stage" / "images"
    folder.mkdir(parents=True)
    now = datetime.now()
    for seconds in range(120):   # each name that VCStage can think of first
        (folder / f"image-{now + timedelta(seconds=seconds):%Y%m%d-%H%M%S}.png").write_text("mine", encoding="utf-8")
    draws.answers["generate_image"] = [draws.image(PNG + b"1", "one"), draws.image(PNG + b"2", "two")]
    peas.say("兩張")
    found = [one.read_bytes() for one in images(peas)]
    assert (found.count(b"mine"), len(found)) == (120, 122) and {PNG + b"1", PNG + b"2"} < set(found)


@pytest.fixture
def version(peas, monkeypatch):  # noqa: F811
    """The version of the stage. A new one makes each open page load again."""
    stage = peas.root / "stage"
    stage.mkdir()
    (stage / "index.html").write_text("<p>舞台</p>", encoding="utf-8")
    monkeypatch.setattr(server, "STAGE", stage)

    def now():
        return this_computer().post("/api/stage/check").json()["version"]
    now()
    return now


def test_an_image_of_the_agent_does_not_load_the_stage_again(peas, draws, version):  # noqa: F811
    draws.answers["generate_image"] = [draws.image(PNG + b"1", "one"), draws.image(PNG + b"2", "two")]
    before = version()
    peas.say("兩張")
    assert len(images(peas)) == 3 and version() == before   # with index.html


def test_a_change_at_the_same_time_as_an_image_loads_the_stage_again(peas, draws, version):  # noqa: F811
    draws.answers["generate_image"] = draws.image()
    before = version()
    peas.say("畫")
    (peas.root / "stage" / "index.html").write_text("<p>新的舞台</p>", encoding="utf-8")
    assert version() == before + 1 == version()


@pytest.mark.parametrize("seen", [True, False], ids=["after a look", "before the first look"])
def test_a_later_change_of_the_image_loads_the_stage_again(peas, draws, version, seen):  # noqa: F811
    draws.answers["generate_image"] = draws.image()
    before = version()
    peas.say("畫")
    if seen:
        assert version() == before
    next(one for one in images(peas) if one.suffix == ".png").write_bytes(PNG + b"other")
    assert version() == before + 1


def test_an_image_that_somebody_puts_there_loads_the_stage_again(peas, draws, version):  # noqa: F811
    draws.answers["generate_image"] = draws.image()
    before = version()
    peas.say("畫")
    assert version() == before
    image = next(one for one in images(peas) if one.suffix == ".png")
    image.with_name("mine.png").write_bytes(PNG)
    assert version() == before + 1
    away = image.replace(peas.root / image.name)
    assert version() == before + 2
    away.replace(image)   # the same file comes back, as after 復原. A page that shows it must load it
    assert version() == before + 3


LARGE = {"most_bytes": 1000}
BAD_IMAGES = {   # name: (what vans-mcp sends, the limits, a word of the reason)
    "a page": (dict(data=b"<html>no</html>", Content_Type="image/png"), {}, "不是圖片"),
    "an svg": (dict(data=b"<svg xmlns='http://www.w3.org/2000/svg'/>", Content_Type="image/svg+xml"), {}, "不是圖片"),
    "nothing": (dict(data=b""), {}, "不是圖片"),
    "it is gone": (dict(status=404), {}, "404"),
    "too large": (dict(data=PNG + b"x" * 2000), LARGE, "太大"),
    "it says too large": (dict(data=PNG, Content_Length="2000"), LARGE, "太大"),
    "cut": (dict(data=PNG, Content_Length="500"), {}, "斷"),
    "slow": (dict(data=[PNG, *[lambda: time.sleep(0.1), b"x"] * 100]), {"seconds": 1}, "太久"),
    "silent": (dict(data=[PNG, lambda: time.sleep(5), b"x"]), {"silent_seconds": 0.5}, "太久"),
}


@pytest.mark.parametrize("name", BAD_IMAGES)
def test_what_is_not_a_good_image_is_not_kept(peas, draws, name):  # noqa: F811
    sent, limits, why = BAD_IMAGES[name]
    peas.put("limits.json", json.dumps(limits))
    draws.answers["generate_image"] = draws.image(**sent)
    started = time.monotonic()
    said = words(peas.say("畫"))
    assert "沒有存" in said and why in said and "generated-images" not in said
    assert images(peas) == [] and (not limits or time.monotonic() - started < 10)


def test_an_image_below_the_limit_is_kept(peas, draws):  # noqa: F811
    peas.put("limits.json", json.dumps(LARGE))
    draws.answers["generate_image"] = draws.image(PNG + b"x" * 900, Content_Length=str(len(PNG) + 900))
    peas.say("畫")
    assert len(images(peas)) == 1


@pytest.fixture
def other():
    fake = FakeVansMcp()
    fake.image()
    yield fake
    fake.close()


def test_only_vans_mcp_can_give_the_image(peas, draws, other):  # noqa: F811
    draws.answers["generate_image"] = [
        draws.image(origin=other.origin), draws.image(status=302, Location=f"{other.origin}/generated-images/one")]
    said = words(peas.say("兩張"))
    assert said.count("沒有存") == 2 and images(peas) == [] and other.asked == []


def test_a_folder_that_leads_out_of_the_project_gets_no_image(peas, draws, tmp_path):  # noqa: F811
    outside = tmp_path / "outside"
    outside.mkdir()
    (peas.root / "stage").mkdir()
    if os.name == "nt":
        import _winapi   # a junction needs no rights
        _winapi.CreateJunction(str(outside), str(peas.root / "stage" / "images"))
    else:
        (peas.root / "stage" / "images").symlink_to(outside)
    draws.answers["generate_image"] = draws.image()
    assert "沒有存" in words(peas.say("畫")) and list(outside.iterdir()) == []


def test_a_refusal_of_generate_image_gets_to_the_agent(peas, draws):  # noqa: F811
    why = "這個課堂還沒有勾選任何生圖模型，請向老師詢問是否可以開放生圖。"
    draws.answers["generate_image"] = draws.refusal("image_generation_disabled", why)
    assert why in words(peas.say("畫")) and images(peas) == []


def test_an_image_without_an_address_is_not_called_saved(peas, draws):  # noqa: F811
    draws.answers["generate_image"] = "已產生圖片（模型：fake）。\n[image: image/png]"   # vans-mcp: above 200 MB
    assert "沒有存" in words(peas.say("畫")) and images(peas) == []


def test_a_reopened_chat_shows_an_answer_with_these_tools_as_before(peas, vans, window):  # noqa: F811
    assert tick(window, generate_image=True, web_search=True)["ok"]
    vans.answers["generate_image"] = vans.image()
    peas.script(畫=[["text", "我先找。"], SEARCH, ["use", SERVER, "generate_image", {"prompt": "鯨魚"}], ["text", "\n畫好了。"]])
    said = words(peas.say("畫"))
    assert "藍鯨" in said and "stage/images/image-" in said
    server.close_peas()   # VCStage starts again
    peas.new_chat()
    assert peas.history("畫") == [("user", "畫"), ("agent", said)]
    [chat] = peas.chat_files()
    kept = chat.read_text(encoding="utf-8")
    assert "stage/images/image-" in kept and "generated-images" not in kept and LINKED_KEY not in kept
    peas.say("你好")   # it goes on with this chat
    assert peas.history("畫") == [("user", "畫"), ("agent", said), ("user", "你好"), ("agent", "你說：你好")]
