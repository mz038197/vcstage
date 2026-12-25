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


# opencc chooses these characters wrong. The numbers are the rows of the table in VC-595. The rows with the letter b are right without our rules, and must stay right.
@pytest.mark.parametrize("given, traditional", [
    pytest.param("这只能用一次、那只能重来", "這只能用一次、那只能重來", id="24-only-can"),
    pytest.param("这只会执行一次、这只会叫做函数", "這只會執行一次、這只會叫做函數", id="24-only-will"),
    pytest.param("这只需要一行、这只需一行", "這只需要一行、這只需一行", id="24-only-needs"),
    pytest.param("这只会影响我的猫", "這只會影響我的貓", id="24-my-cat"),
    pytest.param("这只猫、这只会叫的狗、这只会叫、这只会说话的小鸟、这只能飞的鸟、这只需要照顾的猫",
                 "這隻貓、這隻會叫的狗、這隻會叫、這隻會說話的小鳥、這隻能飛的鳥、這隻需要照顧的貓", id="24b-animals"),
    pytest.param("每只能力不同、这只能力很强、船只能停", "每隻能力不同、這隻能力很強、船隻能停", id="24b-ability"),
    pytest.param("這隻會說話，這隻能飛", "這隻會說話，這隻能飛", id="24b-already-traditional"),
    pytest.param("头发还没干、衣服还没干、毛巾没干、油漆都干了、地板干了", "頭髮還沒乾、衣服還沒乾、毛巾沒乾、油漆都乾了、地板乾了", id="25-dry"),
    pytest.param("还没干完、衣服还没干完、我还没干过、他干了三年、洗衣服干了一天、树干、能干",
                 "還沒幹完、衣服還沒幹完、我還沒幹過、他幹了三年、洗衣服幹了一天、樹幹、能幹", id="25b-do"),
    pytest.param("衣服没干什么、买衣服不干别的、地板干部", "衣服沒幹什麼、買衣服不幹別的、地板幹部", id="25b-do-what"),
    pytest.param("关卡里、关卡里面、函数里、地下城里有怪兽、课本里", "關卡裡、關卡裡面、函數裡、地下城裡有怪獸、課本裡", id="26-in"),
    pytest.param("隧道里面、音乐里", "隧道裡面、音樂裡", id="26-in-more"),
    pytest.param("公里、三公里面前、关卡里程碑、里民、手机里、学校里、海里", "公里、三公里面前、關卡里程碑、里民、手機裡、學校裡、海里", id="26b-mile"),
    pytest.param("里面有面包、后面有面包、一片面包、没有面条、里面有面条", "裡面有麵包、後面有麵包、一片麵包、沒有麵條、裡面有麵條", id="27-bread"),
    pytest.param("里面包含、表面包着、外面包了一层、所有面包含、有面包围、里面条件、方面条件、有面条件",
                 "裡面包含、表面包著、外面包了一層、所有面包含、有面包圍、裡面條件、方面條件、有面條件", id="27b-side"),
    pytest.param("里長、里長伯、里长", "里長、里長伯、里長", id="28-village-head"),
    pytest.param("这里长满草、梦里长大、這裡長滿草", "這裡長滿草、夢裡長大、這裡長滿草", id="28b-grow"),
    pytest.param("干預、不干預、干擾、干预、干扰", "干預、不干預、干擾、干預、干擾", id="29-interfere"),
    pytest.param("这只会跑一次、这只能跑一次、这只会叫一次函数、这只会跳出视窗、这只能叫他来",
                 "這只會跑一次、這只能跑一次、這只會叫一次函數、這只會跳出視窗、這只能叫他來", id="24-program"),
    pytest.param("这只会说话的鹦鹉、这只会跳的青蛙、这只会跳舞的可爱小猫、这只需要喂食的宠物、这只会跑、这只能跑的狗",
                 "這隻會說話的鸚鵡、這隻會跳的青蛙、這隻會跳舞的可愛小貓、這隻需要餵食的寵物、這隻會跑、這隻能跑的狗", id="24b-more-animals"),
    pytest.param("衣服还没干就穿了、毛巾干了吗？", "衣服還沒乾就穿了、毛巾乾了嗎？", id="25-dry-then"),
    pytest.param("洗完衣服干家务、我整理衣服干到半夜、整理衣服干了、地面干道",
                 "洗完衣服幹家務、我整理衣服幹到半夜、整理衣服幹了、地面幹道", id="25b-housework"),
    pytest.param("所有面包起来、有面包裹着、片面条款、有面条纹", "所有面包起來、有面包裹著、片面條款、有面條紋", id="27b-wrap"),
    pytest.param("他當了里長、我們里長說、里長的辦公室", "他當了里長、我們里長說、里長的辦公室", id="28-in-a-sentence"),
    pytest.param("在山里長大、家里長輩說、手機里長按、院子里長出一棵樹", "在山裡長大、家裡長輩說、手機裡長按、院子裡長出一棵樹", id="28b-mixed"),
    pytest.param("饼干預購", "餅乾預購", id="29b-cookie"),
    pytest.param("你带衣服干吗、画水彩干得好、他用抹布干了什么", "你帶衣服幹嗎、畫水彩幹得好、他用抹布幹了什麼", id="25b-why"),
    pytest.param("衣服还没干吗、毛巾都干了吗", "衣服還沒乾嗎、毛巾都乾了嗎", id="25-dry-yet"),
    pytest.param("这只会喷火的龙、这只会偷吃东西的狐狸、那只会攻击玩家的怪物、这只会进化的皮卡丘、这只会睡觉",
                 "這隻會噴火的龍、這隻會偷吃東西的狐狸、那隻會攻擊玩家的怪物、這隻會進化的皮卡丘、這隻會睡覺", id="24b-game"),
    pytest.param("程式里長度、故事里長頸鹿很高、暑假里長高了、圖里長方形、學校里長跑、花園里長的花",
                 "程式裡長度、故事裡長頸鹿很高、暑假裡長高了、圖裡長方形、學校裡長跑、花園裡長的花", id="28b-more-mixed"),
    pytest.param("陳里長、一個里長、里長是我爸爸", "陳里長、一個里長、里長是我爸爸", id="28-name"),
    pytest.param("牛肉干預計明天到、葡萄干預先買好", "牛肉乾預計明天到、葡萄乾預先買好", id="29b-dried"),
    pytest.param("若干預算、干活", "若干預算、幹活", id="29b-some"),
])
def test_a_character_that_opencc_chooses_wrong(router, page, given, traditional):  # noqa: F811
    assert hears(router, page, given) == (traditional, "")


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
