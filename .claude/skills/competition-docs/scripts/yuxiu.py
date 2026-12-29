"""育秀盃的三個功能裡和比賽有關的部分：確認文字、檢查和產生檔案。"""

import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import checklist
import markup
import pictures
import places
import poster
import poster_entry
import proposal
from names import Names
from palettes import DEFAULT_PALETTE, PALETTES
from workspace import Problem, Stop, Unreadable, Workspace, read_text
from yuxiu_entry import (
    EMPTY,
    MAX_BYTES,
    MAX_PAGES,
    NAME,
    PICTURE_FIELDS,
    POSTER_PICTURES,
    SEEN,
    TEXTS,
    WORKS,
    Entry,
    confirmable_files,
    content_problems,
    is_empty,
    load,
    poster_screen,
    seen_picture,
)

# 海報放不下的那一區，和要縮短什麼。名稱和 poster.js 的 data-tight 一樣。
TIGHT_FIXES = {
    "作品名稱": "縮短「文字/作品名稱_中文.md」，最好在 15 個字以內。",
    "作品名稱和一句話介紹": "縮短作品名稱的中文和英文，或「一句話介紹」。",
    "問題和做法": "縮短「問題」和「做法」，先縮英文。",
    "系統架構圖": "縮短「部分」和「連線」裡最長的字，英文先換成短的單字。還是不行就少一條連線。",
    "功能流程圖": "縮短「步驟」和「判斷」裡最長的字，英文先換成短的單字。還是不行就少一個步驟。",
    "實際畫面": "縮短「海報畫面」的重點，或換成比較寬的截圖。",
    "最下面三欄": "縮短「技術」、「測試結果」和「接下來」裡最長的字。",
    "全部": "縮短「問題」、「做法」和重點，或少一個步驟、一個部分。",
}
GRID_FOLDER = "格子圖"
FILE_ORDER = [
    "企劃書.pdf",
    "作品名稱和說明.txt",
    "海報.jpg",
    *(f"{file}.jpg" for file in WORKS.values()),
]


def confirm(workspace: Workspace, wanted: list[str]) -> int:
    """記錄學生確認過的文字和看過的圖片，並印出記錄的是哪一份內容。"""
    names = Names(workspace.root)
    files = confirmable_files()
    pictures_to_see = {f"{SEEN}{title}": title for title in PICTURE_FIELDS}
    wanted = [name.removesuffix(".md") for name in wanted]
    allowed = [*files, *pictures_to_see]
    if unknown := [name for name in wanted if name not in allowed]:
        raise Stop(
            f"不認得「{names.quote('、'.join(unknown))}」。"
            f"可以確認的名稱是：{'、'.join(allowed)}。"
        )
    records = {}
    messages = []
    problems = []
    reminders = []
    for name in wanted:
        if title := pictures_to_see.get(name):
            seen = seen_picture(workspace, title, names)
            if isinstance(seen, Problem):
                problems.append(seen)
                continue
            key, content, file = seen
            records[key] = content
            messages.append(f"已記錄學生看過「{title}」的圖片：{names.quote(file)}\n")
            continue
        try:
            text = read_text(workspace.root / NAME / files[name])
        except Unreadable as error:
            problems.append(error.at(files[name]))
            continue
        if is_empty(name, text):
            problems.append(
                Problem(files[name], "還沒有內容", "先寫好內容，再請學生確認。")
            )
        records[f"{NAME}/{files[name]}"] = text.encode()
        messages.append(f"已記錄學生確認的「{name}」：\n{names.quote(text)}\n")
        reminders += content_problems(name, text, names)
    if problems:
        print("沒有記錄任何確認：")
        checklist.print_problems(problems)
        return 1
    workspace.confirm(records)
    print("\n".join(messages))
    if reminders:
        print("內容已經記錄，但是還有規則沒通過。改完要再確認一次：")
        checklist.print_problems(reminders)
    return 0


def grid(workspace: Workspace) -> int:
    """把海報畫面加上格子，讓學生看著它說重點在哪裡。"""
    names = Names(workspace.root)
    folder = workspace.root / NAME / GRID_FOLDER
    folder.mkdir(exist_ok=True)
    try:
        text = read_text(workspace.root / NAME / poster_entry.FILE)
    except Unreadable:
        text = ""  # 海報.md 的問題由 check 說。這裡只是少畫框。
    marks = poster_entry.mark_places(text, names)
    made, waiting, problems = [], [], []
    for title in POSTER_PICTURES:
        target = folder / f"{title}.png"
        source, is_filled = poster_screen(workspace, title, names)
        if isinstance(source, Problem):
            (problems if is_filled else waiting).append(source)
            target.unlink(missing_ok=True)  # 舊的格子圖不是現在的圖片
            continue
        places.draw_grid(source, marks[title]).save(target)
        now = "、".join(f"「{mark}」" for mark in marks[title])
        made.append(
            f"  {names.quote(str(target))}"
            + (f"\n    紅框是「{poster_entry.FILE}」現在的位置：{now}" if now else "")
        )
    if made:
        print("格子圖做好了，只給學生看位置，不會放進文件：")
        print("\n".join(made))
        print(
            f"欄是 A 到 Z，列是 1 到 {places.ROWS}。請學生打開它，說重點從哪一格到哪一格，"
            "例如「C5 到 H8」。"
        )
    if made and waiting:
        print("還沒有做的：")
        checklist.print_problems(waiting)
    elif not made:
        problems = waiting + problems
    if problems:
        print("做不出格子圖：")
        checklist.print_problems(problems)
    return 1 if problems else 0


def build(workspace: Workspace, write: bool) -> int:
    """檢查全部的規則。write 是 True 時也產生檔案和最後的清單。"""
    names = Names(workspace.root)
    entry, problems = load(workspace, names)
    status = checklist.load_status(workspace, entry, names)
    try:
        files, found = _make_files(entry)
    except Stop:
        if problems:
            print(f"目前有 {len(problems)} 件事要改：")
            checklist.print_problems(problems)
        raise
    problems += found
    if problems:
        print(f"檢查沒有通過，有 {len(problems)} 件事要改：")
        checklist.print_problems(problems)
    else:
        print("檢查全部通過。")
    if status.reminders:
        print("提醒（不影響交件）：")
        checklist.print_problems(status.reminders)
    if write:
        target = workspace.root / NAME / checklist.FILE
        _write_files(workspace, entry, names, files, target, is_draft=bool(problems))
        content = checklist.render(
            NAME,
            problems,
            status.reminders,
            checklist.next_steps(entry, status),
            checklist.DATES,
            before_handing_in="上傳前，自己再看一次每個檔案。",
        )
        target.write_text(content, "utf-8")
        print(f"最後的清單：\n  {names.quote(str(target))}")
    return 1 if problems else 0


def _make_files(entry: Entry) -> tuple[dict[str, bytes], list[Problem]]:
    """產生全部的檔案，回傳內容和檔案本身的問題。檔名還沒有競賽編號。"""
    files = {}
    problems = []
    paper = PALETTES[entry.info.get("配色", DEFAULT_PALETTE)]["paper"]
    # 海報和企劃書各開一個 Chrome，同時做比較快。
    with tempfile.TemporaryDirectory() as name, ThreadPoolExecutor(1) as pool:
        making_poster = pool.submit(poster.make_poster, entry)
        folder = Path(name)
        works = {}
        for title, file in WORKS.items():
            if picture := entry.pictures.get(title):
                page = pictures.make_a3(picture.path, picture.is_mock, paper)
                files[f"{file}.jpg"] = pictures.to_jpeg(page, MAX_BYTES)
                works[title] = folder / f"{file}.jpg"
                works[title].write_bytes(files[f"{file}.jpg"])
        pdf = folder / "企劃書.pdf"
        pages, architecture_fits = proposal.make_pdf(entry, works, pdf)
        files["企劃書.pdf"] = pdf.read_bytes()
        image, tight = making_poster.result()
    files["海報.jpg"] = pictures.to_jpeg(image, MAX_BYTES)
    files["作品名稱和說明.txt"] = _website_text(entry).encode()

    if pages > MAX_PAGES:
        problems.append(
            Problem(
                "企劃書",
                f"現在 {pages} 頁，不能超過 {MAX_PAGES} 頁",
                "縮短文字，或少放畫面2 和畫面3。",
            )
        )
    if not architecture_fits:
        problems.append(
            Problem(
                "企劃書",
                "系統架構圖放不下",
                f"{TIGHT_FIXES['系統架構圖']}改完再請學生確認「{poster_entry.FILE}」。",
            )
        )
    problems += [
        Problem("海報", f"{area}放不下", f"{TIGHT_FIXES[area]}改完再請學生確認。")
        for area in tight
    ]
    for file, content in files.items():
        if len(content) >= MAX_BYTES:
            fix = (
                "少放畫面2 和畫面3，或把細節很多的圖片換成簡單的圖片。"
                if file == "企劃書.pdf"
                else "已經壓到最低品質。把細節很多的圖片換成簡單的圖片。"
            )
            problems.append(
                Problem(
                    file.partition(".")[0],
                    f"檔案有 {len(content):,} 位元組，要小於 {MAX_BYTES:,} 位元組",
                    fix,
                )
            )
    return files, problems


def _website_text(entry: Entry) -> str:
    parts = []
    for name in ("作品名稱_中文", "作品名稱_英文", "作品說明_中文", "作品說明_英文"):
        text = markup.to_plain(entry.texts.get(name, "")) or EMPTY
        parts.append(f"【{TEXTS[name].label}】\n{text}\n")
    return "\n".join(parts)


def _write_files(
    workspace: Workspace,
    entry: Entry,
    names: Names,
    files: dict[str, bytes],
    old_checklist: Path,
    is_draft: bool,
) -> None:
    number = entry.info.get("競賽編號")
    prefix = ("草稿_" if is_draft else "") + (f"{number}_" if number else "")
    paths = workspace.write_outputs(
        NAME,
        {f"{prefix}{name}": files[name] for name in FILE_ORDER if name in files},
        old_checklist,
    )
    print("產生的草稿，還不能交件：" if is_draft else "產生的檔案：")
    for path in paths:
        print(f"  {names.quote(str(path))}")
