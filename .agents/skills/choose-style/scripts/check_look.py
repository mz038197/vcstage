"""看 stage/look/look.json 有沒有寫錯，和淺色、深色的字清不清楚。在專案資料夾執行。它不改檔案。有問題時，結束代碼是 1。"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path.cwd()))   # shell/ of this project

from shell.look import COLOURS, ORIGINAL, READABLE, SETS, from_student, luminance, read

PAIRS = [(text, ground) for text in ("ink", "ink2", "accent") for ground in ("bg", "panel", "page-bg", "page-panel")]
PAIRS += [("ink", "accent-soft"), ("accent", "accent-soft")]   # the open page in the menu, and the labels of the example pages


def contrast(one: str, other: str) -> float:
    dark, light = sorted((luminance(one), luminance(other)))
    return (light + 0.05) / (dark + 0.05)


def hard_to_read(colours: dict[str, dict[str, str]]) -> list[str]:
    found = []
    for name, title in SETS.items():
        now = ORIGINAL[name] | from_student(colours[name])
        for text, ground in PAIRS:
            ratio = contrast(now[text], now[ground])
            if ratio < READABLE:
                place = ("網頁的" if ground.startswith("page-") else "") + COLOURS[ground.removeprefix("page-")]
                found.append(f"{title}：{COLOURS[text]}（{text} {now[text]}）在{place}（{ground} {now[ground]}）上看不清楚。"
                             f"對比是 {ratio:.1f}，至少要 {READABLE}。")
    return found


def problems_of(stage: Path) -> list[str]:
    look = read(stage)
    return look.for_screen()["items"] or hard_to_read(look.colours)


if __name__ == "__main__":
    problems = problems_of(Path("stage"))
    print("\n".join(problems) or "外觀的設定沒有問題。")
    sys.exit(bool(problems))
