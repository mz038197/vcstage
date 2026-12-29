"""育秀盃海報要填的內容：範本、規則，以及架構圖和流程圖的連法。

格式的說明在 references/folder-format.md。
"""

import re
import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass, field
from itertools import permutations

import places
from names import Names
from textrules import TextRule, name_problems, rule_problems
from workspace import Problem, parse_fields

FILE = "海報.md"

YES_NO = ("是", "否")
# 架構圖的三種標題決定位置：使用者在左邊，主體在中間，部分在右邊。
USER, MAIN, PART = "使用者", "主體", "部分"
USER_ICON = "人"
# 名稱和 diagram.js 的 ICONS 一樣。
ICONS = (
    *(USER_ICON, "網頁", "手機", "電腦", "AI", "資料庫", "感測器", "相機"),
    *("聊天", "通知", "雲端", "通用"),
)
FEWEST_PARTS, MOST_PARTS = 3, 6
FIRST_FLOW = "主流程"
SECOND_FLOW = "第二種流程"
END = "結束"
TESTED = "有試用"
NOT_TESTED = "尚未測試"
SCREENS = ("海報畫面1", "海報畫面2")
PLACE_FIX = (
    f"寫格子，例如「C5 到 H8」，只有一格就寫「C5」。欄是 A 到 Z，列是 1 到 {places.ROWS}。"
    "執行 grid 育秀盃，請學生看著格子圖說。"
)
NUMBER = re.compile(r"\d{1,3}(/\d{1,3}|%)?")


def _zh(maximum: int, minimum: int = 1, **options: bool) -> TextRule:
    return TextRule("", minimum, maximum, one_line=True, by_width=True, **options)


def _en(maximum: int, minimum: int = 1, **options: bool) -> TextRule:
    return TextRule(
        "",
        *(minimum, maximum, "個字母"),
        one_line=True,
        by_width=True,
        english=True,
        **options,
    )


@dataclass(frozen=True)
class Group:
    """一種標題。maximum 大於 0 時，標題後面有號碼，例如「部分1」。"""

    # 每個欄位可以寫什麼：一段文字、幾個選項，或在別的地方檢查（None）。
    fields: dict[str, TextRule | tuple[str, ...] | None]
    minimum: int = 1
    maximum: int = 0
    # 可以留空白的欄位。
    optional: tuple[str, ...] = ()

    def titles(self, name: str) -> list[str]:
        if not self.maximum:
            return [name]
        return [f"{name}{number}" for number in range(1, self.maximum + 1)]


# 樣式的欄位。圖的樣子由小程式決定，所以不收。
STYLE_FIELD = re.compile(
    r"\s*(?:[-*]\s+)?\**\s*("
    r"[^：:]{0,6}(?:顏色|底色|配色|背景|大小|尺寸|字級|字體|字型|粗細|座標|寬度?|高度?|樣式|風格|對齊)"
    r"|[xy]|color|size|font[-\w ]*|width|height|style|position|left|top"
    r")\s*\**\s*[：:]",
    re.IGNORECASE,
)

# 長度是照版面訂的：最長的內容和最多的方塊，用最小的字也放得下。
MARK = Group({"位置": None, "中文": _zh(10), "英文": _en(24), "預計": YES_NO}, 1, 2)
PART_FIELDS = {
    "圖示": ICONS,
    "中文": _zh(8, may_be_english=True),
    "英文": _en(20),
    "做什麼": _zh(10),
    "預計": YES_NO,
}
GROUPS = {
    "一句話介紹": Group({"中文": _zh(26, 8), "英文": _en(75, 10)}),
    "問題": Group({"中文": _zh(40, 12), "英文": _en(110, 20)}),
    "做法": Group({"中文": _zh(40, 12), "英文": _en(110, 20)}),
    USER: Group({"中文": _zh(8), "英文": _en(20), "做什麼": _zh(10)}, 1, 4),
    # 主體的方塊比較大，所以「做什麼」可以比較長。
    MAIN: Group(PART_FIELDS | {"做什麼": _zh(20)}),
    PART: Group(PART_FIELDS, 0, 4),
    "兩種流程": Group({FIRST_FLOW: _zh(6), SECOND_FLOW: _zh(6)}, 0),
    "連線": Group(
        {
            "從": None,
            "到": None,
            "中文": _zh(8),
            "英文": _en(20),
            "流程": (FIRST_FLOW, SECOND_FLOW),
            "預計": YES_NO,
        },
        *(2, 12),
        optional=("流程",),
    ),
    "步驟": Group({"中文": _zh(10), "英文": _en(20), "預計": YES_NO}, 3, 8),
    "判斷": Group(
        {
            "接在": None,
            "中文": _zh(8),
            "英文": _en(14),
            "可以": _zh(3, is_answer=True),
            "可以英文": _en(6, is_answer=True),
            "不行": _zh(3, is_answer=True),
            "不行英文": _en(6, is_answer=True),
            "不行時做": _zh(8),
            "不行時做英文": _en(20),
            "再接到": None,
            "預計": YES_NO,
        },
        *(0, 2),
        optional=("不行時做", "不行時做英文"),
    ),
    **{f"{screen}重點": MARK for screen in SCREENS},
    "技術": Group(
        {"用途": _zh(6), "工具": _zh(8, may_be_english=True), "英文": _en(14)}, 2, 4
    ),
    "測試結果": Group(
        {
            "狀態": (TESTED, NOT_TESTED),
            "數字": None,
            "中文": _zh(16),
            "英文": _en(40),
            "沒成功": _zh(15),
        },
        optional=("數字", "中文", "英文", "沒成功"),
    ),
    "接下來": Group({"時間": _zh(6), "事": _zh(10), "英文": _en(16)}, 1, 3),
}
TITLES = {
    title: tuple(group.fields)
    for name, group in GROUPS.items()
    for title in group.titles(name)
}

# 架構圖一邊的高度，單位是海報的像素。diagram.js 的 sizes(0) 要和這裡一樣。
SIDE_HEIGHT = 1166
PART_HEIGHT = 234
LINK_HEIGHT = 158
PART_GAP = 22
NEIGHBOUR_LINK_HEIGHT = 146

Fields = dict[str, str]


@dataclass
class Poster:
    """學生確認過的海報內容。名字已經換成「（名字）」。"""

    # 每個標題的欄位，只有寫了內容的標題。
    sections: dict[str, Fields] = field(default_factory=dict)
    # 給 diagram.js 畫圖的資料。連法有問題、畫不出來時是 None。
    architecture: dict | None = None
    flow: dict | None = None

    def group(self, name: str) -> list[Fields]:
        """同一種標題寫了內容的每一段，照號碼的順序。"""
        titles = GROUPS[name].titles(name)
        return [self.sections[title] for title in titles if title in self.sections]


def parse(text: str, names: Names) -> tuple[Poster, list[Problem]]:
    text, styles = _without_styles(text, names)
    parsed, problems = parse_fields(text, FILE, TITLES, names.quote)
    problems += styles
    sections = {
        title: parsed[title].fields
        for title in TITLES
        if title in parsed and any(parsed[title].fields.values())
    }
    for name, group in GROUPS.items():
        problems += _group_problems(name, group, sections, names)
    problems += _test_problems(sections.get("測試結果", {}), names)
    problems += _mark_problems(sections, names)
    masked = {
        title: {name: names.mask(value) for name, value in fields.items()}
        for title, fields in sections.items()
    }
    # 名字換掉以後，「從」和部分的名稱還是一樣，所以可以用換過的內容畫圖。
    # 名字檔讀不出來時沒有換，所以訊息引用內容時還是要用 names.quote。
    poster = Poster(masked)
    poster.architecture, found = _architecture(poster, names)
    problems += found
    poster.flow, found = _flow(poster, names)
    return poster, problems + found


def _without_styles(text: str, names: Names) -> tuple[str, list[Problem]]:
    """拿掉改樣式的欄位，例如「顏色：紅」，並說明樣式由小程式決定。"""
    lines, problems = [], []
    for line in text.splitlines():
        match = STYLE_FIELD.match(line)
        if match:
            problems.append(
                Problem(
                    FILE,
                    f"不能設定「{names.quote(match[1])}」",
                    "刪掉這一行。方塊、線和字的樣子由小程式決定，每一組的海報才會一樣整齊。"
                    "這裡只寫內容。海報的顏色在「基本資料.md」選配色。",
                )
            )
        else:
            lines.append(line)
    return "\n".join(lines), problems


def _problem(what: str, fix: str) -> Problem:
    return Problem(FILE, what, f"{fix}改完再請學生確認。")


def _group_problems(
    name: str, group: Group, sections: dict[str, Fields], names: Names
) -> list[Problem]:
    problems = []
    titles = group.titles(name)
    filled = [title for title in titles if title in sections]
    needed = titles[: group.minimum]
    if group.maximum and len(filled) >= group.minimum:
        # 中間不能空一段。空的地方只說第一個。
        gaps = [t for t in titles[: len(filled)] if t not in sections]
        needed = []
        if gaps:
            problems.append(
                _problem(
                    f"{gaps[0]}是空的，但是{filled[-1]}有內容",
                    f"把後面的往前移，從「{titles[0]}」開始不跳號。",
                )
            )
    for title in titles:
        if title in sections or title in needed:
            problems += _field_problems(title, group, sections.get(title, {}), names)
    return problems


def _field_problems(
    title: str, group: Group, fields: Fields, names: Names
) -> list[Problem]:
    problems = []
    for name, rule in group.fields.items():
        value = fields.get(name, "")
        part = f"{title}（{name}）"
        problems += name_problems(names, FILE, value, f"{part}：")
        if not value and name in group.optional:
            continue
        if isinstance(rule, TextRule):
            rule = TextRule(**(vars(rule) | {"label": part}))
            problems += rule_problems(rule, FILE, value, f"{part}：")
        elif not value:
            choices = f"，填{_choices(rule)}其中一個" if rule else ""
            problems.append(
                _problem(f"{title}：還沒填「{name}」", f"補上「{name}」{choices}。")
            )
        elif rule and value not in rule:
            hint = "沒有合適的就用「通用」。" if name == "圖示" else ""
            problems.append(
                _problem(
                    f"{title}：{name}不能是「{names.quote(value)}」",
                    f"只能填{_choices(rule)}其中一個。{hint}",
                )
            )
    return problems


def _choices(values: Iterable[str]) -> str:
    return "、".join(f"「{value}」" for value in values)


def _test_problems(fields: Fields, names: Names) -> list[Problem]:
    problems = []
    number = fields.get("數字", "")
    if number and not NUMBER.fullmatch(unicodedata.normalize("NFKC", number)):
        problems.append(
            _problem(
                f"測試結果：數字不能是「{names.quote(number)}」",
                "只寫數字，例如「4/5」、「92%」或「12」。單位寫在「中文」。",
            )
        )
    state = fields.get("狀態")
    if state == TESTED:
        problems += [
            _problem(f"測試結果：還沒填「{name}」", "照第 9 題寫試用的結果。")
            for name in ("中文", "英文")
            if not fields.get(name)
        ]
    elif state == NOT_TESTED:
        problems += [
            _problem(
                f"測試結果：狀態是「{NOT_TESTED}」，不能有「{name}」",
                f"刪掉「{name}」的內容。真的試用過，就把狀態改成「{TESTED}」。",
            )
            for name in ("數字", "沒成功")
            if fields.get(name)
        ]
        if bool(fields.get("中文")) != bool(fields.get("英文")):
            problems.append(
                _problem(
                    "測試結果：「中文」和「英文」只填了一個",
                    "兩個都填打算怎麼試用，或兩個都留空白。",
                )
            )
    return problems


def mark_places(text: str, names: Names) -> dict[str, list[places.Place]]:
    """每張海報畫面現在的位置，寫錯的不算。其他欄位還沒寫好也可以用。"""
    sections = parse_fields(text, FILE, TITLES, names.quote)[0]
    return {
        screen: [
            place
            for title in MARK.titles(f"{screen}重點")
            if title in sections
            and (place := places.parse(sections[title].fields.get("位置", "")))
        ]
        for screen in SCREENS
    }


def _mark_problems(sections: dict[str, Fields], names: Names) -> list[Problem]:
    problems = []
    for screen in SCREENS:
        found = []
        for title in MARK.titles(f"{screen}重點"):
            value = sections.get(title, {}).get("位置", "")
            if not value:
                continue  # 欄位的檢查已經說過
            if place := places.parse(value):
                found.append(place)
                continue
            old = f"「{value}」這種寫法不用了。" if value in places.OLD_PLACES else ""
            problems.append(
                _problem(
                    f"{title}：位置不能是「{names.quote(value)}」", f"{old}{PLACE_FIX}"
                )
            )
        if len(found) == 2 and found[0].overlaps(found[1]):
            problems.append(
                _problem(
                    f"{screen}的兩個框「{found[0]}」和「{found[1]}」疊在一起",
                    "請學生再看一次格子圖，選兩塊沒有重疊的地方（相鄰可以），或只留一個重點。",
                )
            )
    return problems


# 架構圖


def _architecture(poster: Poster, names: Names) -> tuple[dict | None, list[Problem]]:
    """部分放在哪一邊、每條線怎麼連。畫不出來時說明要改什麼。"""
    left, mains, right = (
        [t for t in GROUPS[name].titles(name) if t in poster.sections]
        for name in (USER, MAIN, PART)
    )
    parts = {title: poster.sections[title] for title in (*left, *mains, *right)}
    if not left or not mains:
        return None, []  # 欄位的檢查已經說過
    problems = []
    if not FEWEST_PARTS <= len(parts) <= MOST_PARTS:
        problems.append(
            _problem(
                f"架構圖現在有 {len(parts)} 個方塊，要 {FEWEST_PARTS}～{MOST_PARTS} 個"
                f"（{USER}、{MAIN}和{PART}合起來算）",
                "問學生作品還用到什麼，例如 AI 或存資料的地方，再加一個「部分」。"
                if len(parts) < FEWEST_PARTS
                else "把很像的兩個合成一個。",
            )
        )
    by_name: dict[str, str] = {}
    for title, part in parts.items():
        name = _key(part.get("中文", ""))
        if name and name in by_name:
            problems.append(
                _problem(
                    f"{by_name[name]}和{title}的中文名稱一樣，連線分不出是哪一個",
                    "換成兩個不同的名稱。",
                )
            )
        if name:
            by_name.setdefault(name, title)
    if problems:
        return None, problems

    main = mains[0]
    links, problems = _links(poster, parts, by_name, main, names)
    if not links:
        return None, problems
    unlinked = [t for t in parts if not any(t in (k["from"], k["to"]) for k in links)]
    problems += [
        _problem(
            f"{title}「{names.quote(parts[title].get('中文', ''))}」沒有連線",
            "加一條從它開始或到它那裡的連線，或刪掉這個部分。",
        )
        for title in unlinked
    ]
    sides = {}
    for side, titles in (("left", left), ("right", right)):
        sides[side], found = _arrange(titles, links, parts, side, names)
        problems += found
    if any(sides[side] is None for side in sides):
        return None, problems

    everything_planned = all(parts[t].get("預計") == "是" for t in (main, *right))
    flows = poster.sections.get("兩種流程", {})
    return {
        "parts": {
            title: {
                "icon": USER_ICON if title in left else _icon(part),
                "zh": part.get("中文", ""),
                "en": part.get("英文", ""),
                "role": part.get("做什麼", ""),
                "planned": part.get("預計") == "是" and not everything_planned,
            }
            for title, part in parts.items()
        },
        "main": main,
        **sides,
        "links": [
            link | {"planned": link["planned"] and not everything_planned}
            for link in links
        ],
        "allPlanned": everything_planned,
        "flows": [flows.get(FIRST_FLOW, ""), flows.get(SECOND_FLOW, "")]
        if any(link["second"] for link in links)
        else [],
    }, problems


def _icon(part: Fields) -> str:
    # 寫錯的圖示已經說過，草稿先用通用的。
    return part.get("圖示") if part.get("圖示") in ICONS else ICONS[-1]


def _key(name: str) -> str:
    return re.sub(r"\s", "", unicodedata.normalize("NFKC", name)).casefold()


def _links(
    poster: Poster,
    parts: dict[str, Fields],
    by_name: dict[str, str],
    main: str,
    names: Names,
) -> tuple[list[dict], list[Problem]]:
    problems = []
    links = []
    number = 0
    for title in GROUPS["連線"].titles("連線"):
        if not (fields := poster.sections.get(title)):
            continue
        ends = []
        for name in ("從", "到"):
            value = fields.get(name, "")
            end = value if value in parts else by_name.get(_key(value))
            if value and not end:
                known = _choices(
                    dict.fromkeys(
                        names.quote(part.get("中文", "")) for part in parts.values()
                    )
                )
                problems.append(
                    _problem(
                        f"{title}：「{name}」找不到叫「{names.quote(value)}」的部分",
                        f"照抄部分的中文名稱，現在有{known}。",
                    )
                )
            ends.append(end)
        if not ends[0] or not ends[1]:
            continue
        start, end = ends
        ends_zh = [names.quote(parts[t].get("中文", "")) for t in ends]
        if start == end:
            problems.append(
                _problem(
                    f"{title}：起點和終點都是「{ends_zh[0]}」",
                    "改成兩個不同的部分。它自己做的事寫在「做什麼」。",
                )
            )
            continue
        crossing = start.startswith(USER) != end.startswith(USER)
        if main not in ends and crossing:
            middle = names.quote(parts[main].get("中文", ""))
            problems.append(
                _problem(
                    f"{title}：畫不出「{ends_zh[0]}」直接連到「{ends_zh[1]}」的線，"
                    f"因為{USER}在左邊，其他部分在右邊，線會穿過中間的「{middle}」",
                    f"問學生資料是不是先到「{middle}」。是的話，改成兩條連線："
                    f"「{ends_zh[0]}」到「{middle}」，再從「{middle}」到「{ends_zh[1]}」。",
                )
            )
            continue
        second = fields.get("流程") == SECOND_FLOW
        number += not second
        links.append(
            {
                "from": start,
                "to": end,
                "zh": fields.get("中文", ""),
                "en": fields.get("英文", ""),
                "second": second,
                "number": 0 if second else number,
                "planned": "是"
                in (fields.get("預計"), *(parts[t].get("預計") for t in ends)),
                "title": title,
            }
        )
    flows = poster.sections.get("兩種流程")
    has_second = any(link["second"] for link in links)
    if has_second and not flows:
        problems.append(
            _problem(
                f"有連線是「{SECOND_FLOW}」，但是還沒寫「兩種流程」",
                f"在「## 兩種流程」寫「{FIRST_FLOW}」和「{SECOND_FLOW}」各是什麼。",
            )
        )
    elif flows and links and not has_second:
        problems.append(
            _problem(
                f"寫了「兩種流程」，但是沒有連線是「{SECOND_FLOW}」",
                f"在第二種流程的連線寫「流程：{SECOND_FLOW}」。只有一種流程時，刪掉「兩種流程」。",
            )
        )
    if links and all(link["second"] for link in links):
        problems.append(
            _problem(
                f"每條連線都是「{SECOND_FLOW}」，沒有{FIRST_FLOW}",
                f"把使用者最常用的那幾條改成「流程：{FIRST_FLOW}」。",
            )
        )
    return links, problems


def _arrange(
    titles: list[str],
    links: list[dict],
    parts: dict[str, Fields],
    side: str,
    names: Names,
) -> tuple[list[str] | None, list[Problem]]:
    """一邊由上到下的順序，有連線的兩個部分要相鄰。"""
    where = "左邊（使用者）" if side == "left" else "右邊"
    pairs = [
        (link["from"], link["to"])
        for link in links
        if link["from"] in titles and link["to"] in titles
    ]
    for order in permutations(titles):
        if all(abs(order.index(a) - order.index(b)) == 1 for a, b in pairs):
            break
    else:
        neighbours = "、".join(
            f"「{names.quote(parts[a].get('中文', ''))}」"
            f"和「{names.quote(parts[b].get('中文', ''))}」"
            for a, b in dict.fromkeys(pairs)
        )
        return None, [
            _problem(
                f"架構圖的{where}有畫不出來的連線：{neighbours}不能同時都上下相鄰",
                "一個部分最多和上面、下面各一個部分直接連。問學生其中一條是不是先經過主體，"
                "是的話改成經過主體的連線。",
            )
        ]
    need = PART_GAP * (len(order) - 1)
    for title in order:
        ends = [(link["from"], link["to"]) for link in links]
        to_main = sum(title in pair and not set(pair) <= set(titles) for pair in ends)
        need += max(PART_HEIGHT, LINK_HEIGHT * to_main)
    joined = {frozenset(pair) for pair in pairs}
    need += NEIGHBOUR_LINK_HEIGHT * len(pairs) - PART_GAP * len(joined)
    if need > SIDE_HEIGHT:
        return None, [
            _problem(
                f"架構圖的{where}放不下：{len(order)} 個部分和它們的連線太多",
                "把意思相近、方向一樣的兩條連線合成一條，或把很像的兩個部分合成一個。",
            )
        ]
    return list(order), []


# 流程圖


def _flow(poster: Poster, names: Names) -> tuple[dict | None, list[Problem]]:
    titles = GROUPS["步驟"].titles("步驟")
    steps = [title for title in titles if title in poster.sections]
    if len(steps) < GROUPS["步驟"].minimum or steps != titles[: len(steps)]:
        return None, []  # 欄位的檢查已經說過
    problems: list[Problem] = []
    decisions: dict[int, dict] = {}
    planned = []
    for title in GROUPS["判斷"].titles("判斷"):
        if not (fields := poster.sections.get(title)):
            continue
        after = _step(fields.get("接在", ""), steps)
        target = _step(fields.get("再接到", ""), steps)
        goes_to_end = fields.get("再接到") == END
        found = _decision_problems(title, fields, after, target, steps, names)
        if after in decisions:
            found.append(
                _problem(
                    f"{title}：{steps[after]}後面已經有一個判斷",
                    "一個步驟後面只能接一個判斷。在兩個判斷中間加一個步驟，或合成一個判斷。",
                )
            )
        problems += found
        if found or after is None or (target is None and not goes_to_end):
            continue
        planned.append(fields.get("預計") == "是")
        decisions[after] = {
            "zh": fields.get("中文", ""),
            "en": fields.get("英文", ""),
            "yes": [fields.get("可以", ""), fields.get("可以英文", "")],
            "no": [fields.get("不行", ""), fields.get("不行英文", "")],
            "other": [fields.get("不行時做", ""), fields.get("不行時做英文", "")],
            "target": target,
            "planned": planned[-1],
        }
    if problems:
        return None, problems
    planned += [poster.sections[title].get("預計") == "是" for title in steps]
    nodes = []
    for index, title in enumerate(steps):
        fields = poster.sections[title]
        nodes.append(
            {
                "step": index,
                "zh": fields.get("中文", ""),
                "en": fields.get("英文", ""),
                "planned": fields.get("預計") == "是",
            }
        )
        if index in decisions:
            nodes.append(decisions[index])
    if all(planned):
        nodes = [node | {"planned": False} for node in nodes]
    return {"nodes": nodes, "allPlanned": all(planned)}, []


def _step(value: str, steps: list[str]) -> int | None:
    value = re.sub(r"\s", "", unicodedata.normalize("NFKC", value))
    return steps.index(value) if value in steps else None


def _decision_problems(
    title: str,
    fields: Fields,
    after: int | None,
    target: int | None,
    steps: list[str],
    names: Names,
) -> list[Problem]:
    problems = []
    known = f"「{steps[0]}」到「{steps[-1]}」"
    if (value := fields.get("接在")) and after is None:
        problems.append(
            _problem(
                f"{title}：「接在」找不到「{names.quote(value)}」",
                f"寫判斷前面的那一步，只能是{known}其中一個。",
            )
        )
    elif after == len(steps) - 1:
        problems.append(
            _problem(
                f"{title}：接在最後一步{steps[-1]}的後面，「可以」那條路沒有下一步",
                "在後面再加一個步驟，寫「可以」時會做什麼，或把判斷接在前面的步驟。",
            )
        )
    value = fields.get("再接到")
    if value and value != END and target is None:
        problems.append(
            _problem(
                f"{title}：「再接到」找不到「{names.quote(value)}」",
                f"只能寫{known}其中一個，或「{END}」。",
            )
        )
    action = bool(fields.get("不行時做"))
    if action != bool(fields.get("不行時做英文")):
        problems.append(
            _problem(
                f"{title}：「不行時做」和「不行時做英文」只填了一個",
                "兩個都填，或兩個都留空白。",
            )
        )
    if not action and target is not None and after is not None and target > after:
        problems.append(
            _problem(
                f"{title}：「{names.quote(fields.get('不行', ''))}」那條路直接接到後面的{steps[target]}，"
                "看不出和另一條路有什麼不同",
                "在「不行時做」寫作品這時候做什麼。沒有做別的事，就不用畫這個判斷。",
            )
        )
    return problems


# 範本


def template() -> str:
    """只有一定要填的標題。其他的標題在需要時再加。"""
    lines = [
        "# 育秀盃海報的內容",
        "",
        "<!--",
        "作品名稱不用寫，小程式會用「文字/作品名稱」。圖片寫在「圖片說明.md」。",
        "每個標題的意思和完整的例子，在 skill 的 references/folder-format.md 的「海報.md」。",
        "字數：中文和標點算 1 個字，英文字母、數字和空格算半個字。英文算字母，空格也算。",
        "可以再加的標題：使用者2～4、部分3～4、兩種流程、連線3～12、步驟4～8、判斷1～2、",
        "海報畫面1重點2、海報畫面2重點2、技術3～4、接下來2～3。",
        "重點的位置寫格子，例如「C5 到 H8」。格子圖用 grid 育秀盃 產生。",
        "-->",
    ]
    for name, group in GROUPS.items():
        shown = 2 if name == PART else group.minimum
        for title in group.titles(name)[:shown]:
            limits = "，".join(
                f"{field_name}{rule.limits}"
                if isinstance(rule, TextRule)
                else f"{field_name}填{_choices(rule)}"
                for field_name, rule in group.fields.items()
                if rule
            )
            lines += ["", f"## {title}", f"<!-- {limits} -->"]
            lines += [f"{field_name}：" for field_name in group.fields]
    return "\n".join(lines) + "\n"
