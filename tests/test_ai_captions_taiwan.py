"""即時字幕: the words are in the traditional characters of Taiwan (docs/adr/0015). The rules are in shell/taiwan.py.

As in test_ai_captions.py, the test is the page and the router is a local fake. The router gives simplified characters.
"""

import sys

import pytest
from fake_router import router, write_key  # noqa: F401 (router is a fixture)
from test_ai_captions import page, time_passes, vcstage  # noqa: F401 (fixtures)
from window_project import folder  # noqa: F401 (a fixture)

from shell import taiwan


def hears(router, page, *parts, **options):  # noqa: F811
    """What is on the page after the router gave these final parts."""
    one = page()
    one.send(type="start", **options)
    assert one.gets() == {"type": "started"}
    there = router.realtime.connection()
    for number, text in enumerate(parts):
        there.final(f"item_{number}", text)
        words = one.words()
    return words


def test_the_draft_and_the_final_text_are_traditional(router, page):  # noqa: F811
    one = page().starts()
    there = router.realtime.connection()
    there.words("item_1", "你叫什么")
    assert one.words() == ("", "你叫什麼")
    there.final("item_1", "你叫什么名字？今天过得好吗？")
    assert one.words() == ("你叫什麼名字？今天過得好嗎？", "")
    there.words("item_2", "我过得很好哦。")
    assert one.words() == ("你叫什麼名字？今天過得好嗎？", "我過得很好哦。")


def test_a_word_in_two_parts_is_converted_as_one(router, page):  # noqa: F811
    assert hears(router, page, "我的头", "发很长") == ("我的頭髮很長", "")


def test_a_draft_that_changes_the_text_before_it_loses_nothing(router, page):  # noqa: F811
    one = page().starts()
    there = router.realtime.connection()
    there.final("item_1", "头发干")
    assert one.words() == ("頭髮乾", "")
    there.words("item_2", "嘛")
    assert one.words() == ("頭髮乾", "嘛")   # the text before the draft does not change yet
    there.final("item_2", "嘛剪短？")
    assert one.words() == ("頭髮幹嘛剪短？", "")


# The rows are the table in the comment on VC-595.
@pytest.mark.parametrize("simplified, traditional", [
    ("看视频", "看影片"),
    ("视频通话", "視訊通話"),
    ("电视频道、卫视频道、影视频道、央视频道、公视频道", "電視頻道、衛視頻道、影視頻道、央視頻道、公視頻道"),
    ("收视频率", "收視頻率"),
    ("电视频繁换台、电视频段、重视频次", "電視頻繁換台、電視頻段、重視頻次"),
    ("看视频道歉、用视频道具", "看影片道歉、用影片道具"),
    ("视频率先上线、视频频繁卡住", "影片率先上線、影片頻繁卡住"),
    ("闪电视频", "閃電視頻"),   # nobody can tell it from the row of 電視頻繁
    ("土豆、日本土豆很好吃、这本土豆食谱、土豆腐烂了", "馬鈴薯、日本馬鈴薯很好吃、這本馬鈴薯食譜、馬鈴薯腐爛了"),
    ("本土豆腐、本土豆花、乡土豆腐", "本土豆腐、本土豆花、鄉土豆腐"),
    ("头发干了", "頭髮乾了"),
    ("头发干嘛剪、头发干什么剪、剪头发干活", "頭髮幹嘛剪、頭髮幹什麼剪、剪頭髮幹活"),
    ("校园歧视频传、巡视频率、探视频率、检视频率", "校園歧視頻傳、巡視頻率、探視頻率、檢視頻率"),
    ("无视频繁的警告、忽视频率、华视频道、民视频道", "無視頻繁的警告、忽視頻率、華視頻道、民視頻道"),
    ("剪头发干啥、洗头发干些什么", "剪頭髮幹啥、洗頭髮幹些什麼"),
    ("本土豆类作物、混凝土豆腐渣工程、本土豆浆、本土豆干、本土豆芽", "本土豆類作物、混凝土豆腐渣工程、本土豆漿、本土豆乾、本土豆芽"),
    ("软件", "軟體"), ("柔软", "柔軟"), ("网络", "網路"), ("联络", "聯絡"), ("红豆", "紅豆"),
    ("台湾", "台灣"), ("臺北", "台北"), ("颱風", "颱風"),
    ("文件、对象、项目", "文件、對象、項目"),   # they also have another meaning in Taiwan
    ("今天過得好嗎？Hello, Vans!", "今天過得好嗎？Hello, Vans!"),
])
def test_the_words_of_taiwan(router, page, simplified, traditional):  # noqa: F811
    assert hears(router, page, simplified) == (traditional, "")


@pytest.mark.parametrize("languages, text", [
    (None, "過國"), (["zh-tw"], "過國"), (["en", "zh-tw", "ko"], "過國"),
    (["en"], "过国"), (["ja"], "过国"), (["zh-tw", "ja"], "过国"), (["jpn", "zh-tw"], "过国"), (["zh"], "过国"),
    (["zh-tw", "zh"], "过国"), (["zh-tw", "zh-cn"], "过国"), (["zh-hk", "zh-tw"], "过国"), (["zh-tw", "yue"], "过国"),
    (["zh-tw", "cdo"], "过国"), (["zh-tw", "chi"], "过国"),
], ids=str)
def test_only_chinese_of_taiwan_without_japanese_or_another_chinese(router, page, languages, text):  # noqa: F811
    assert hears(router, page, "过国", languages=languages) == (text, "")


@pytest.mark.parametrize("keywords, spoken, text", [
    ([], "余先生住这里", "餘先生住這裡"),
    (["余先生"], "余先生住这里，餘先生住這裡", "余先生住這裡，余先生住這裡"),
    (["余家堃", "余宏峯", "余喆"], "余家堃、余宏峯、余喆过来了", "余家堃、余宏峯、余喆過來了"),   # not in Big5
    (["温昇豪", "張恒"], "温昇豪、張恒过来了", "温昇豪、張恒過來了"),
    (["后里"], "我住在后里", "我住在后里"),   # opencc does not change the name alone
    (["周杰倫"], "今天有周杰伦的演唱会", "今天有周杰倫的演唱會"),
    (["余"], "余先生", "餘先生"),   # one character is in too many words
    (["软件", "过关", "活着"], "用软件过关，他还活着", "用軟體過關，他還活著"),   # simplified keywords
    (["土豆"], "土豆和馬鈴薯", "土豆和馬鈴薯"),
    (["余先生", "余先生的店"], "余先生的店", "余先生的店"),
    (["余先生"], "其余先生都走了", "其余先生都走了"),   # a known limit: the name wins
])
def test_a_traditional_name_in_the_keywords_stays(router, page, keywords, spoken, text):  # noqa: F811
    assert hears(router, page, spoken, keywords=keywords) == (text, "")


def test_a_conversion_that_changes_the_text_before_it_is_not_a_new_word(router, page, time_passes):  # noqa: F811
    one = page().starts()
    there = router.realtime.connection()
    there.final("item_1", "头发干")
    one.words()
    there.words("item_2", "嘛")
    assert one.words() == ("頭髮乾", "嘛")
    time_passes(2 * 60)
    there.final("item_2", "嘛")   # the same words, but 「乾」 becomes 「幹」
    assert one.words() == ("頭髮幹嘛", "")
    time_passes(61)
    assert one.ends()[1]["code"] == "no_words"


@pytest.fixture
def no_opencc(monkeypatch):
    monkeypatch.setitem(sys.modules, "opencc", None)   # an import is an ImportError
    taiwan.load.cache_clear()
    yield
    taiwan.load.cache_clear()


def test_without_opencc_the_words_are_as_the_router_gives_them(router, page, no_opencc):  # noqa: F811
    assert hears(router, page, "今天过得好吗？", keywords=["余先生"]) == ("今天过得好吗？", "")
