"""把 AI 服務給的中文轉成台灣繁體（docs/adr/0015）。簡體字和一些中國用語會換掉，本來就是繁體的字也會經過這裡。

opencc 只換字（s2tw）。下面的 STAYS 和 WORDS 修正它選錯的字，WORDS 也換用語。每次都要給整段文字，因為「头」和「发」分開轉會變成「頭發」。
有些電腦裝不了 opencc（例如 Windows ARM）。那時文字照 AI 服務給的顯示，其他功能照常。
"""

from __future__ import annotations

import re
from functools import lru_cache
from typing import Sequence

# opencc 轉完以後才換，所以左邊是繁體。長的詞寫在前面。左邊可以寫不該換的情況，例如「電視頻道」裡有「視頻」。
# 分不出來時不換，因為改壞正確的詞比留著一個中國用語更糟。常有別的意思的詞不要放，例如「文件」「對象」「項目」。
BEFORE_VIEW = "電衛影收央公華民中台臺監注重歧巡探檢無忽近遠凝直仰俯輕鄙蔑漠審珍正斜弱透環窺敵"   # 和「視」是一個詞
DRY = "頭髮|衣服|褲子|襪子|鞋子|毛巾|抹布|油漆|顏料|水彩|膠水|墨水|地板|地面|泥土|黏土"   # 會濕也會乾的東西
WORDS = [(re.compile(old), new) for old, new in (
    ("視頻通話", "視訊通話"),
    (f"(?<![{BEFORE_VIEW}])視頻(?!道(?![歉具]))", "影片"),
    ("軟件", "軟體"),
    ("網絡", "網路"),
    ("土豆(?<![本鄉凝]土豆)|土豆(?!腐(?!爛)|[花漿乾干芽類])", "馬鈴薯"),
    ("頭髮幹(?![嘛什麼活啥]|些[什啥])", "頭髮乾"),
    # 「衣服還沒幹」是乾，「衣服還沒幹完」和「洗衣服幹了一天」是做事
    (f"(?<![洗擦拖刷做買賣剪掃理摺折換完好])({DRY})((?:還|都|也|全|已經|終於|不|沒有?)*)"
     "幹(?=$|[，。！？、；,.!?\\s透呢吧啊的就]|(?<=[還都也全經於不沒有]幹)嗎|所以|了(?![一兩二三四五六七八九十幾好多很半什啥]))", r"\1\2乾"),
    ("(關卡|函數|地下城|課本|劇本|副本|隧道|音樂)里(?![程長民])", r"\1裡"),
    ("(?:(?<=(?<!所)有)|(?<=[一兩二三四五六七八九十幾這那每半]片))面(?=包(?![含括圍裹住起覆紮裝著了])|條(?![件款約目文理紋]))", "麵"),
    ("臺", "台"),
)]
# opencc 不應該改的字，改回 AI 服務給的字。第一種看 AI 服務給的文字，第二種看 opencc 轉完的文字。
# 原本就是「隻」時，改回來還是「隻」。「這隻會叫」和「這隻需要照顧的貓」是動物，所以不改。「這只會跑一次」是程式。
# 「里長」前面要看得出是人，因為「手機里長按」是「裡」。
BEFORE_A_HEAD = "個个位任了當当是選选們们的找問问請请和跟與与由新老前陳陈林黃黄張张李王吳吴劉刘蔡楊杨許许鄭郑謝谢郭洪邱曾廖賴赖徐周葉叶蘇苏"
STAYS_IN_GIVEN = re.compile(
    f"(?:(?<![^，。！？、；：,.!?\\s])|(?<=[{BEFORE_A_HEAD}]))里(?=長(?![大輩滿按出草得著期時久度頸高方條跑花東]|了[一很好滿]))"
    "|(?<![餅饼])干(?=預(?![購訂售計先])|擾)")
ACTS = "(?:叫(?![做作出他她你我])|跳(?![出到過轉])|[飛咬爬游跑動吃睡]|說話|唱歌)(?![一兩二三四五六七八九十幾][次遍個下行])"
ABOUT_AN_ANIMAL = ("[^，。！？、；\\s]{0,8}(?<![我你您他她它們])的[^，。！？、；\\s]{0,4}"
                   "(?:[貓狗鳥兔熊雞鴨鵝豬虎鼠猴龜蟲蛙鵡鷹獅豹蛇魚馬牛羊龍狐狼蝶蜂蟹獸]|[大小]象|動物|寵物|怪物|精靈|寶可夢|皮卡丘|史萊姆)")
STAYS_IN_CHANGED = re.compile(f"(?<=[這那])隻(?=[會能](?!{ACTS}|[力量源])|需)(?!{ABOUT_AN_ANIMAL})")
RARE_IN_NAMES = "峯温恒"   # 台灣的名字也用。它們不在 Big5，而且 opencc 會改，所以看起來像簡體字
FIRST_MARK = 0xE000        # 轉換時代替名字的字。Unicode 留給程式自己用，AI 服務不會給


@lru_cache(maxsize=None)
def load():
    """opencc 的兩種轉換：(轉成台灣繁體, 轉成簡體)。不能用時是 None。第一次要讀檔案。"""
    try:
        import opencc
        return opencc.OpenCC("s2tw"), opencc.OpenCC("t2s")
    except Exception:   # 沒有安裝，或它的檔案壞了：字幕不可以因此不能用
        return None


def traditional(text: str, names: Sequence[str] = ()) -> str:
    """台灣繁體的 text。names 是學生給的人名、地名，已經是繁體時照原樣，例如「余先生」不會變成「餘先生」。"""
    if load() is None:
        return text
    names = sorted((name for name in names if len(name) > 1 and not _has_simplified(name)), key=len, reverse=True)
    changed = load()[0].convert(text)
    if len(changed) == len(text):   # opencc 一個字換一個字，所以位置一樣
        for wrong, where in ((STAYS_IN_GIVEN, text), (STAYS_IN_CHANGED, changed)):
            for at in (found.start() for found in wrong.finditer(where)):
                changed = changed[:at] + text[at] + changed[at + 1:]
        changed = _mark(changed, _simplified(text), names)
    for old, new in WORDS:
        changed = old.sub(new, changed)
    for number, name in enumerate(names):
        changed = changed.replace(chr(FIRST_MARK + number), name)
    return changed


def _mark(changed: str, simplified: str, names: list[str]) -> str:
    """把名字換成一個代替的字，WORDS 就不會改到它。用簡體比對，因為 AI 服務給的名字可能是簡體或繁體。"""
    for number, name in enumerate(names):
        mark, looks = chr(FIRST_MARK + number), _simplified(name)
        while (at := simplified.find(looks)) >= 0:
            changed, simplified = (one[:at] + mark + one[at + len(name):] for one in (changed, simplified))
    return changed


@lru_cache(maxsize=None)
def _simplified_character(character: str) -> str:
    simplified = load()[1].convert(character)
    return simplified if len(simplified) == 1 else character


def _simplified(text: str) -> str:
    """一個字一個字轉，所以同一個名字在每一句都一樣。"""
    return "".join(map(_simplified_character, text))


def _has_simplified(name: str) -> bool:
    """有沒有只在簡體用的字。「余」和「后」兩邊都用，所以不算。"""
    return any(not _in_big5(character) and character not in RARE_IN_NAMES and load()[0].convert(character) != character
               for character in name)


def _in_big5(character: str) -> bool:
    try:
        character.encode("big5")
    except UnicodeEncodeError:
        return False
    return True
