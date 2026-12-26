"""即時通話: the words of both sides on the page are in the traditional characters of Taiwan (docs/adr/0016). The rules are in
shell/taiwan.py, and test_ai_captions_taiwan.py has their cases. The values and the results of the tools do not change.

As in test_ai_call.py, the test is the page and the router is a local fake. The router gives simplified characters.
"""

import pytest
from fake_router import router  # noqa: F401 (router is a fixture)
from test_ai_call import call  # noqa: F401 (a fixture)
from test_ai_call_my_tools import answers_with, asked, project, results, talk  # noqa: F401 (project and talk are fixtures)
from test_ai_call_page_tools import SHOW_MENU, begins, gives
from test_ai_call_rules import interrupted, shows
from test_ai_captions import page, vcstage  # noqa: F401 (fixtures)
from test_ai_captions_taiwan import no_opencc  # noqa: F401 (a fixture)
from window_project import folder  # noqa: F401 (a fixture)


def test_the_words_of_both_sides_are_traditional_as_a_draft_and_at_the_end(router, call):  # noqa: F811
    one = call().starts()
    there = router.realtime.connection()
    there.begins_answer()
    there.places("item_1", None)
    there.words("item_1", "欢迎光临")
    shows(one, ("ai", "歡迎光臨", False))
    there.all_words("item_1", "欢迎光临，这是台湾的软件。")
    there.ends_answer()
    ai = "ai", "歡迎光臨，這是台灣的軟體。", True
    shows(one, ai)
    there.user_is_ready("user_1", "item_1")
    there.user_words("user_1", "我要两个", final=False)
    shows(one, ai, ("user", "我要兩個", False))
    there.user_words("user_1", "我要两个面包。")
    shows(one, ai, ("user", "我要兩個麵包。", True))


@pytest.mark.parametrize("languages, text", [
    (["zh-tw", "en"], "過國"), (["ja", "zh-tw"], "过国"), (["en"], "过国"), (["zh-tw", "zh-cn"], "过国"), (["yue", "zh-tw"], "过国"),
], ids=str)
def test_the_languages_of_the_page_decide_for_both_sides(router, call, languages, text):  # noqa: F811
    one = call().starts(languages=languages)
    there = router.realtime.connection()
    there.all_words("item_1", "过国")
    there.user_words("user_1", "过国")
    shows(one, ("ai", text, True), ("user", text, True))


def test_japanese_characters_do_not_change(router, call):  # noqa: F811
    one = call().starts(languages=["ja", "zh-tw"])
    there = router.realtime.connection()
    there.all_words("item_1", "学校の図書館で会いましょう。")
    there.user_words("user_1", "国会の写真を見ました。")
    shows(one, ("ai", "学校の図書館で会いましょう。", True), ("user", "国会の写真を見ました。", True))


def test_a_word_in_two_parts_is_converted_as_one(router, call):  # noqa: F811
    one = call().starts()
    there = router.realtime.connection()
    there.begins_answer()
    there.places("item_1", None)
    there.words("item_1", "你的头")
    shows(one, ("ai", "你的頭", False))
    there.words("item_1", "发很长")
    shows(one, ("ai", "你的頭髮很長", False))


def test_an_interrupted_sentence_is_cut_before_the_conversion(router, call):  # noqa: F811
    one = call().starts()
    interrupted(router, one, "土豆、软件、欢迎再来")   # 「馬鈴薯」 is longer than 「土豆」
    one.send(type="heard", item="item_1", ms=1000)   # the half of the sound
    shows(one, ("ai", "馬鈴薯、軟體", True))


def test_the_values_and_the_result_of_my_tool_do_not_change(talk, project):  # noqa: F811
    one, there = talk("order_snack")
    answers_with(there, ("call_1", "order_snack", {"name": "余国华", "snack": "面包"}))
    there.wait_for(lambda: asked(there))
    assert project.rows() == [("余国华", "面包")]
    assert results(there) == [("call_1", "做完了。結果：已登記：余国华，面包")]
    there.user_words("user_1", "我要面包")
    shows(one, ("user", "我要麵包", True))


def test_the_values_and_the_result_of_a_function_of_the_page_do_not_change(talk):  # noqa: F811
    one, there = talk(SHOW_MENU)
    gives(one, begins(one, there, {"kind": "热的面包"}), ok=True, result="有 3 种面包")
    there.wait_for(lambda: asked(there))
    assert results(there) == [("call_1", "做完了。結果：有 3 种面包")]


def test_without_opencc_the_call_works_and_the_words_are_as_the_router_gives_them(router, call, no_opencc):  # noqa: F811
    one = call().starts()
    router.realtime.connection().user_words("user_1", "我要两个面包。")
    shows(one, ("user", "我要两个面包。", True))
