"""扶輪盃的三個功能裡和比賽有關的部分：確認文字、檢查和填好主辦的 pptx。"""

import checklist
import rotary_layout
from names import Names
from rotary_entry import (
    NAME,
    Entry,
    confirmable_files,
    content_problems,
    is_empty,
    load,
)
from rotary_pptx import DRAFT, RotaryFile
from workspace import FOLDER_NAME, Problem, Stop, Unreadable, Workspace, read_text

FILL_IN = "在 PowerPoint 填組別、學校和組員"
DATES = [
    "2027-01-08：扶輪盃報名截止。把原型概念說明和家長同意書交給老師。",
    "2027-01-21 中午 12 點：海報檔案截止，要寄給主辦單位。寄到哪裡，請問老師。",
    "2027-01-22 中午 12 點：海報紙截止，要交給主辦單位。怎麼交，請問老師。",
]


def confirm(workspace: Workspace, wanted: list[str]) -> int:
    """記錄學生確認過的文字，並印出記錄的是哪一份內容。"""
    names = Names(workspace.root)
    files = confirmable_files()
    wanted = [name.removesuffix(".md") for name in wanted]
    if unknown := [name for name in wanted if name not in files]:
        raise Stop(
            f"不認得「{names.quote('、'.join(unknown))}」。"
            f"可以確認的名稱是：{'、'.join(files)}。"
        )
    records = {}
    messages = []
    problems = []
    reminders = []
    for name in wanted:
        file = files[name]
        try:
            text = read_text(workspace.root / NAME / file)
        except Unreadable as error:
            problems.append(error.at(file))
            continue
        if is_empty(name, text):
            problems.append(Problem(file, "還沒有內容", "先寫好內容，再請學生確認。"))
        records[f"{NAME}/{file}"] = text.encode()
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


def build(workspace: Workspace, write: bool) -> int:
    """檢查全部的規則。write 是 True 時也填好 pptx，並寫最後的清單。"""
    names = Names(workspace.root)
    entry, problems = load(workspace, names)
    items, found = rotary_layout.lay_out(entry)
    problems += found
    if problems:
        print(f"檢查沒有通過，有 {len(problems)} 件事要改：")
        checklist.print_problems(problems)
    poster = RotaryFile(workspace)
    if not problems:
        print("檢查全部通過。")
    if write:
        poster.fill(items)
        poster.save(is_draft=bool(problems))
        where = f"在「{FOLDER_NAME}」裡，就是學生放進去的那個 pptx。"
        if problems:
            print(f"填好的草稿，還不能交件：\n  {where}檔名的開頭是「{DRAFT}」。")
        else:
            print(f"填好的海報：\n  {where}")
        target = workspace.root / NAME / checklist.FILE
        content = checklist.render(
            NAME,
            problems,
            [],
            _next_steps(entry),
            DATES,
            before_handing_in=f"交件前，自己{FILL_IN}，再看一次整張海報。",
        )
        target.write_text(content, "utf-8")
        print(f"最後的清單：\n  {names.quote(str(target))}")
        print(f"請學生自己{FILL_IN}。再執行 make 時，這三欄不會變。")
    return 1 if problems else 0


def _next_steps(entry: Entry) -> list[str]:
    steps = [f"自己{FILL_IN}。已經填好就不用再填"]
    if any("預計" in text for text in entry.texts.values()):
        steps.append("做好海報上寫「預計」的功能，再改文字")
    if mocks := [title for title, picture in entry.pictures.items() if picture.is_mock]:
        steps.append(f"把示意圖換成真的截圖：{'、'.join(mocks)}")
    if any("尚未測試" in text for text in entry.texts.values()):
        steps.append("找人試用作品，把真的結果寫進海報")
    return steps
