"""海報的 3 組配色。學生用名稱選一組。

field 是上半部的大色塊，accent 是圖形，number 是步驟的數字，paper 是底色，
band 是最下面的色塊。on_ 開頭的是放在那個顏色上的文字。
number 也是標題、圖的線和主體的顏色。panel 是架構圖後面的淺色塊，second 是第二種流程的線，
muted 是預計的虛線，soft 是最下面色塊裡的淺色字。
"""

PALETTES = {
    "晴空": {
        "field": "#1a49c9",
        "on_field": "#ffffff",
        "accent": "#ffc531",
        "paper": "#f3f7ff",
        "ink": "#0d1f4f",
        "number": "#1a49c9",
        "panel": "#dfe8ff",
        "second": "#0d1f4f",
        "muted": "#56658f",
        "soft": "#b9cbff",
        "band": "#0d1f4f",
        "on_band": "#ffffff",
    },
    "森林": {
        "field": "#0c5a45",
        "on_field": "#ffffff",
        "accent": "#ff9166",
        "paper": "#f1f8f2",
        "ink": "#0b2f26",
        "number": "#0c5a45",
        "panel": "#d8ecdf",
        "second": "#9c3a12",
        "muted": "#53706a",
        "soft": "#b3dfca",
        "band": "#0b2f26",
        "on_band": "#ffffff",
    },
    "暖陽": {
        "field": "#ffb924",
        "on_field": "#35174d",
        "accent": "#ff7a45",
        "paper": "#fff8ea",
        "ink": "#35174d",
        "number": "#6b2f96",
        "panel": "#ffecc4",
        "second": "#a83c0b",
        "muted": "#75608a",
        "soft": "#e2c6f6",
        "band": "#35174d",
        "on_band": "#ffffff",
    },
}
DEFAULT_PALETTE = "晴空"


def css_variables(name: str) -> str:
    """一組配色的 CSS 變數，加上 diagram.css 要用的名稱。"""
    colors = PALETTES[name]
    diagram = {
        "line": colors["number"],
        "fill": colors["number"],
        "fill_edge": colors["number"],
        "on_fill": "#ffffff",
    }
    return "".join(
        f"--{key.replace('_', '-')}:{color};"
        for key, color in (colors | diagram).items()
    )
