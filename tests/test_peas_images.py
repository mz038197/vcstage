"""The 圖片 that the student sends to a PEAS agent (VC-695): where the files are, what the program gets, what an opened Session
shows, and when the files are gone. Only the HTTP entries of VCStage are used, and fake_peas.py takes the place of the program.
The images are made here."""

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest
from clients import this_computer
from fake_router import router  # noqa: F401 (router is a fixture)
from peas_project import peas, until  # noqa: F401 (fixtures)
from test_chat_images import JPEG, PNG, WEBP, image

from shell import peas_tools, server
from shell.mitac import MitacError

ALL = [image(), image(PNG, "image/png"), image(WEBP, "image/webp")]


def files(peas):
    """The image files of all Sessions."""
    return [path for path in (peas.root / ".vcstage" / "peas" / "chats").rglob("*.*") if path.suffix in (".jpg", ".png", ".webp")]


def messages(peas, name):
    answer = peas.open(name)
    assert answer.status_code == 200
    return answer.json()["messages"]


def images(peas, name):
    """The 圖片 of the messages of the student."""
    return [one.get("images") for one in messages(peas, name) if one["role"] == "user"]


# --- what the program gets, and what the student sees again


def test_the_program_gets_the_image_files_and_the_most_of_the_chat(peas):
    assert peas.say("比較", images=ALL)[-1] == {"done": True}
    peas.say("謝謝")
    first, second = peas.starts()
    assert [(peas.root / path).read_bytes() for path in first["images"]] == [JPEG, PNG, WEBP]
    assert [Path(path).suffix for path in first["images"]] == [".jpg", ".png", ".webp"]
    assert first["message"] == "比較" and first["max_images"] == second["max_images"] == 10
    assert second["images"] == []


def test_an_opened_chat_shows_the_images_also_after_a_restart(peas):
    peas.say("比較", images=ALL)
    peas.say("這張呢", images=[image()])
    peas.say("謝謝")
    peas.restart()
    assert images(peas, "比較") == [ALL, [image()], None]
    assert messages(peas, "比較")[0] == {"role": "user", "text": "比較", "images": ALL}


def test_a_moved_project_still_has_its_images(peas, monkeypatch, tmp_path):
    peas.say("看", images=[image()])
    peas.restart()
    moved = tmp_path / "moved"
    shutil.copytree(peas.root, moved)
    [old] = files(peas)
    old.unlink()
    monkeypatch.setattr(server, "ROOT", moved)
    monkeypatch.setattr(server, "AGENTS_FILE", moved / "agents.json")
    assert images(peas, "看") == [[image()]]


def test_the_images_do_not_go_into_git(peas):
    peas.say("看", images=[image()])
    [path] = peas.starts()[0]["images"]
    repo = server.STATIC.parent.parent
    assert subprocess.run(["git", "check-ignore", "-q", path], cwd=repo).returncode == 0
    listed = (repo / "publish" / "student-files.txt").read_text(encoding="utf-8").splitlines()
    assert ".gitignore" in listed   # so it is the same for the students


def test_the_test_of_step_4_sends_no_image(peas):
    peas.say("測試", test=True, images=[image()])
    assert [start["images"] for start in peas.starts()] == [[]] and files(peas) == []


def test_the_images_of_a_page_are_not_in_a_chat(peas):
    peas.say("看", images=[image()])
    before = files(peas)
    this_computer().post("/api/agent/ask", json={"question": "推薦點心", "agent": "船長", "images": [image(PNG, "image/png")]})
    assert files(peas) == before and images(peas, "看") == [[image()]] and peas.sessions() == ["看"]


# --- only the images of this Session


def test_a_missing_or_broken_file_keeps_its_place(peas):
    peas.say("比較", images=ALL)
    first, second, _third = (peas.root / path for path in peas.starts()[0]["images"])
    first.unlink()
    second.write_bytes(b"<html>")
    assert images(peas, "比較") == [[None, None, ALL[2]]]
    assert peas.say("再來")[-1] == {"done": True}


def test_the_chat_file_cannot_open_another_file(peas):
    peas.say("別人的", images=[image()])
    [other] = peas.starts()[0]["images"]
    peas.new_chat()
    peas.say("看", images=[image()])
    [own] = peas.starts()[1]["images"]
    folder, name = own.rsplit("/", 1)
    (peas.root / "a.jpg").write_bytes(JPEG)
    (peas.root / folder / "a.jpg").write_bytes(JPEG)   # VCStage gave no file this name
    wrong = [other, "a.jpg", f"{folder}/../../../../../a.jpg", f"{folder}/a.jpg", str(peas.root / own), f"{folder}/./{name}",
             f"{own}:x", f"{own}\n", "", None, 5, [], {}]
    rows = [{"role": "user", "content": "一", "images": [{"path": path, "media_type": "image/jpeg"} for path in wrong]},
            {"role": "user", "content": "二", "image_path": other}, {"role": "user", "content": "三", "images": [own, None, {}]},
            {"role": "user", "content": "四", "images": 5}]
    [chat] = [path for path in peas.chat_files() if path.stem in own]
    with chat.open("a", encoding="utf-8") as file:
        file.writelines(json.dumps(row) + "\n" for row in rows)
    assert images(peas, "看") == [[image()], [None] * len(wrong), [None], [None] * 3, None]


def link(at, to):
    if os.name == "nt":   # a junction needs no rights
        import _winapi
        _winapi.CreateJunction(str(to), str(at))
    else:
        at.symlink_to(to, target_is_directory=True)


def test_a_folder_that_is_a_link_shows_and_deletes_nothing_outside(peas, tmp_path):
    peas.say("看", images=[image()])
    [path] = files(peas)
    outside = tmp_path / "outside"
    path.parent.rename(outside)
    link(path.parent, outside)
    assert images(peas, "看") == [[None]]
    assert peas.say("再來")[-1] == {"done": True}
    assert peas.delete("看").status_code == 200
    assert (outside / path.name).read_bytes() == JPEG and not os.path.lexists(path.parent)


def test_a_new_image_does_not_go_through_a_link(peas, tmp_path):
    peas.say("看")
    [chat] = peas.chat_files()
    (tmp_path / "outside").mkdir()
    link(chat.with_suffix(".images"), tmp_path / "outside")
    peas.say("這張", images=[image()])
    assert list((tmp_path / "outside").iterdir()) == [] and images(peas, "看") == [None, [image()]]


def test_an_old_chat_goes_on(peas):
    peas.say("舊的")
    peas.restart()
    assert messages(peas, "舊的") == [{"role": "user", "text": "舊的"}, {"role": "agent", "text": "你說：舊的"}]
    assert peas.say("看", images=[image()])[-1] == {"done": True}
    assert images(peas, "舊的") == [None, [image()]]


# --- 刪除


def test_a_deleted_chat_takes_only_its_images_with_it(peas):
    peas.say("一", images=ALL)
    peas.new_chat()
    peas.say("二", images=[image()])
    assert peas.delete("一").status_code == 200
    assert len(files(peas)) == 1 and images(peas, "二") == [[image()]]
    assert {path.stem for path in (peas.root / ".vcstage" / "peas" / "chats" / "captain").iterdir()} == {peas.chat_files()[0].stem}


def test_a_chat_that_is_deleted_during_a_reply_loses_its_images_at_the_end(peas):
    peas.script(長=[["work", "tool-done"]])
    talk = peas.begins("長", images=[image()])
    peas.got("長")
    assert peas.delete("長").status_code == 200
    assert len(files(peas)) == 1   # the agent can still read it
    peas.put("tool-done")
    talk.end()
    until(lambda: not files(peas))
    assert not list((peas.root / ".vcstage" / "peas" / "chats" / "captain").iterdir())


def test_a_deleted_agent_takes_its_images_with_it(peas):
    peas.say("看", images=[image()])
    peas.turns_to("cook", "廚師")
    peas.say("菜", images=[image()])
    server.STATE.peas.delete_chats("peas", "captain")
    [left] = files(peas)
    assert left.parent.parent.name == "cook"


# --- a message that is not in the chat leaves no image


@pytest.mark.parametrize("step", [["error", "refused", 400, None], ["error", "not_saved"], ["bug"], ["exit", 3]], ids=str)
def test_a_failed_message_leaves_no_image_and_the_older_ones_stay(peas, step):
    peas.say("看", images=[image()])
    peas.script(壞=[["text", "開頭"], step])
    assert "error" in peas.say("壞", images=ALL)[-1]
    assert len(files(peas)) == 1 and images(peas, "看") == [[image()]]


def test_the_first_message_that_fails_leaves_no_image(peas):
    peas.script(壞=[["error", "refused", 400, None]])
    assert "error" in peas.say("壞", images=ALL)[-1]
    assert files(peas) == []


def test_a_message_that_did_not_get_to_the_program_leaves_no_image(peas, monkeypatch):
    def no_tools(*_given, **_named):
        raise MitacError("不知道")
    with monkeypatch.context() as during:
        during.setattr(peas_tools, "servers", no_tools)
        assert "不知道" in peas.error("看", images=[image()])["error"]
    assert files(peas) == [] and peas.starts() == []


def test_a_file_that_nobody_can_write_is_an_error_and_leaves_nothing(peas, monkeypatch):
    write = Path.write_bytes

    def full(path, data):
        if path.suffix == ".png":
            raise OSError(28, "No space left on device")
        return write(path, data)
    with monkeypatch.context() as during:
        during.setattr(Path, "write_bytes", full)
        assert ".vcstage" in peas.error("看", images=ALL)["error"]
    assert files(peas) == [] and peas.starts() == []
    assert peas.say("再來", images=[image()])[-1] == {"done": True}


def test_after_a_stop_the_image_stays_with_its_message(peas):
    peas.script(長=[["text", "開頭"], ["wait", "never"]])
    talk = peas.begins("長", images=[image()])
    peas.got("長")
    talk.stop()
    talk.end()
    assert peas.say("再來", after_stop=True)[-1] == {"done": True}   # it waits until the stopped one ended
    assert images(peas, "長") == [[image()], None]


def test_a_stop_before_the_program_has_the_message_leaves_no_image(peas):
    peas.script(長=[["work", "tool-done"]])
    first = peas.begins("長")
    peas.got("長")
    first.stop()
    second = peas.begins("不要了", images=[image()])
    until(lambda: server.STATE.reply and server.STATE.reply[0] == second.reply_id)
    second.stop()
    assert second.end() == []
    peas.put("tool-done")
    peas.say("再來")
    assert files(peas) == []


def test_a_program_that_ends_after_the_save_keeps_the_image(peas):
    assert "自己結束了" in peas.error("存好就結束", images=[image()])["error"]
    assert images(peas, "存好就結束") == [[image()]]


def test_the_next_message_removes_the_image_that_a_crash_left(peas):
    """VCStage ended between the image and the row of the message."""
    peas.say("看", images=[image()])
    [kept] = files(peas)
    kept.with_name("0" * 16 + ".jpg").write_bytes(JPEG)
    peas.restart()
    assert images(peas, "看") == [[image()]]   # it is the open one again
    peas.say("再來")
    assert files(peas) == [kept]


def test_a_broken_chat_keeps_its_images(peas):
    peas.say("看", images=[image()])
    [chat] = peas.chat_files()
    chat.write_bytes(b"{")
    assert "壞了" in peas.error("再來", images=[image()])["error"]
    assert len(files(peas)) == 1
