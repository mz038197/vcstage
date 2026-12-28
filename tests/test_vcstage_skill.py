"""The vcstage skill: one copy, SKILL.md says when to read each file in references/, and the files are there."""

import re
import shutil
import subprocess
from pathlib import Path

import pytest
from test_page_agents import stage  # noqa: F401 (fixture)

from shell import ai_call, ai_call_tools, ai_captions, ai_interpret, chat_images, page_question, peas_agreement, peas_docs, peas_skills, peas_tools

REPO = Path(__file__).resolve().parent.parent
SKILL = REPO / ".agents" / "skills" / "vcstage"
SETUP = REPO / "SETUP.md"
FILES = [SKILL / "SKILL.md", *sorted((SKILL / "references").glob("*.md"))]


def text_of(path):
    return path.read_text(encoding="utf-8")


def test_the_table_in_skill_md_has_each_reference():
    table = re.findall(r"^\|.*\| `references/([\w-]+\.md)` \|$", text_of(SKILL / "SKILL.md"), re.MULTILINE)
    assert sorted(table) == [path.name for path in FILES[1:]]


@pytest.mark.parametrize("path", [*FILES, SETUP], ids=lambda path: path.name)
def test_each_reference_that_a_file_names_is_there(path):
    assert [name for name in re.findall(r"references/([\w-]+\.md)", text_of(path)) if not (SKILL / "references" / name).is_file()] == []


def test_setup_md_has_the_sentence_for_a_project_without_the_steps():
    sentence = re.search(r"^> .*https://github\.com/mz038197/vcstage-template .*$", text_of(SETUP), re.MULTILINE)
    assert ".agents/skills/vcstage/references/update-vcstage.md" in sentence[0]


def test_the_bash_command_prints_a_clone_path_that_every_program_can_open(tmp_path):
    """Git Bash calls the temporary folder /tmp. Other programs on Windows look for that in C:\\tmp (VC-459)."""
    command = re.search(r"```bash\n\s*(.*mktemp.*)\n", text_of(SKILL / "references" / "update-vcstage.md"))[1]
    subprocess.run(["git", "init", "--quiet", "--bare", str(tmp_path / "template.git")], check=True)
    command = command.replace("https://github.com/mz038197/vcstage-template.git", f"'{(tmp_path / 'template.git').as_posix()}'")
    git = Path(shutil.which("git")).resolve()   # on Windows, "bash" alone can be the one of WSL
    bash = next((str(place / "bin" / "bash.exe") for place in git.parents if (place / "bin" / "bash.exe").is_file()), "bash")
    done = subprocess.run([bash, "-c", command], capture_output=True, check=True)
    clone = Path(done.stdout.decode("utf-8").splitlines()[-1])
    try:
        assert (clone / ".git").is_dir()
    finally:
        shutil.rmtree(clone, ignore_errors=True)


def test_each_code_that_a_page_reads_about_is_a_code_of_vcstage():
    comment = text_of(REPO / "stage" / "agent.js").split("const agent =")[0]
    told = set(re.findall(r'"([a-z]+_[a-z_]+)"', comment))
    assert {"not_linked", "source_closed", "agent_not_created"} <= told <= set(page_question.ERRORS)
    skill = text_of(SKILL / "references" / "ask-agent-from-page.md")
    assert {"not_linked", "source_closed"} <= set(re.findall(r"`([a-z]+_[a-z]+)`", skill)) & set(page_question.ERRORS)


def test_the_skill_names_each_choice_of_a_peas_agent():
    told = text_of(SKILL / "references" / "peas-agent.md")
    assert [key for key in ("model", *peas_tools.NEW_AGENT) if f"`{key}`" not in told] == []


def test_the_skill_keeps_the_agreement_for_the_student():
    rules = text_of(SKILL / "SKILL.md")
    agreed = peas_agreement.path(REPO).relative_to(REPO).as_posix()
    key = "~/" + peas_agreement.KEY_FILE.relative_to(Path.home()).as_posix()
    line = next(line for line in rules.splitlines() if agreed in line)
    assert key in line and "學生自己" in line


def test_the_student_reads_about_each_group_of_tools(tmp_path):
    for_students = text_of(SETUP).split("\n## 給老師")[0]
    part = for_students.split("\n### 三組工具\n")[1].split("\n### ")[0]
    groups = [group["name"] for group in peas_tools.shown(tmp_path, "cook", lambda: (None, ""))["groups"]]
    assert len(groups) == 3 and [name for name in groups if f"**{name}**" not in part] == []


@pytest.mark.parametrize("case, shown, not_shown", [
    ("以前在 Agent Builder 選好的 agent，用 PEAS 也可以用", ["直接回答", "沒有提示"], ["一句話", "建立 agent"]),   # C1
    ("以前沒有選過，專案有可以用的 agent", ["一句話", "貼給 Coding Agent"], ["建立 agent"]),   # C2
    ("以前沒有選過，專案也沒有可以用的 agent", ["只有「＋ 建立 agent」"], ["一句話"]),   # C3
    ("以前在 Agent Builder 選好的 agent，專案裡沒有它的 Agent 設定",
     ["這個網頁需要", "「自己建立」", "「打開「連線設定」」"], ["一句話", "直接回答"]),   # C4
    ("以前在 Agent Builder 選好的 agent，它的 Agent 設定寫錯了", ["這個網頁需要", "寫錯了什麼"], ["自己建立", "直接回答"]),   # C5
], ids=["C1", "C2", "C3", "C4", "C5"])
def test_the_student_reads_what_happens_with_peas_when_a_page_names_no_agent(case, shown, not_shown):
    """One case for each row of the table of VC-553. What VCStage does is in test_peas_page_question.py."""
    [text] = re.findall(rf"^  - {case}：(.*)$", text_of(SETUP), re.MULTILINE)
    assert all(words in text for words in shown) and not any(words in text for words in not_shown)


def test_the_skill_has_one_copy():
    assert not (REPO / ".claude" / "skills" / "vcstage").exists()


# --- the 圖片 of a 網頁提問 in the documents (docs/adr/0022)
ASK = SKILL / "references" / "ask-agent-from-page.md"
IMAGES = "## 傳圖片給 agent"


def example_with_images():
    return re.search(r"```html\n(<!doctype html>.*?)```", part_of(ASK, "### 完整的範例"), re.DOTALL)[1]


def test_the_limits_of_the_images_in_the_documents_are_the_limits_of_vcstage():
    comment = text_of(REPO / "stage" / "agent.js").split("const agent =")[0]
    for text in (comment, part_of(ASK, IMAGES), part_of(SETUP, "### 用網頁傳圖片")):
        assert f"最多 {chat_images.MOST} 張" in text and f"{chat_images.LARGEST // 1024 // 1024} MB" in text
        assert "JPG、PNG" in text and "WebP" in text and "整次都不送" in text
        assert chat_images.NO_TEXT in text


def test_the_coding_agent_reads_about_the_images_of_a_page():
    told = part_of(ASK, IMAGES)
    assert re.search(r"agent\.ask\(.*\{ agent: \"[^\"]+\", images: \[", told)
    assert "bad_images" in page_question.ERRORS and "整次都不送" in line_with(told, "- **`bad_images`**")
    assert "images_refused" in page_question.ERRORS and "看不懂圖片" in line_with(told, "- **`images_refused`**")
    assert "先傳到" in line_with(told, "手機")
    assert "同學的電腦" in line_with(told, "不能問 agent")
    assert "再送一次" in line_with(told, "不記得上一次的圖片")
    assert all(words in line_with(told, "明白說要留") for words in ("先告訴", "`stage/`", "資料庫", "git", "`--host`", "同學"))
    assert "學生要求時才加" in line_with(told, "個人資料")


def test_the_main_file_leads_to_the_part_about_images():
    rules = text_of(SKILL / "SKILL.md")
    assert "picture" in rules.split("\n---\n")[0]   # the description: when an agent opens this skill
    assert "圖片" in line_with(rules, "| `references/ask-agent-from-page.md` |")


def test_vcstage_sees_which_agent_the_example_with_images_asks(stage):  # noqa: F811
    stage.file("homework.html", example_with_images())
    assert stage.found() == ({"作業老師": ["homework.html"]}, [], [])


def test_the_example_with_images_shows_the_answer_only_as_text():
    example = example_with_images()
    assert "textContent = await agent.ask(" in example and "innerHTML" not in example and "localStorage" not in example


def test_the_student_reads_the_rules_of_a_page_with_images():
    told = part_of(SETUP, "### 用網頁傳圖片")
    assert "網頁問 agent 時不能傳圖片" not in text_of(SETUP)
    assert "先傳到這台電腦" in line_with(told, "手機") and "同學的電腦" in told
    assert "刪掉" in line_with(told, "回答完") and "再送一次" in told
    assert all(words in line_with(told, "想留下圖片") for words in ("Coding Agent", "git", "`--host`"))


# --- 即時字幕 in the documents


def test_each_code_of_the_captions_that_a_page_reads_about_is_a_code_of_vcstage():
    comment, program = text_of(REPO / "stage" / "ai.js").split("\nconst ai =")
    told = set(re.findall(r'"([a-z]+(?:_[a-z]+)*)"', comment.split("結束的 code")[1].split("// 例子")[0]))
    ends = {code for code, _ in (ai_captions.STOPPED, ai_captions.TIME_LIMIT, ai_captions.NO_WORDS)}
    assert ends | {"microphone_lost", "busy", "not_open", "class_not_started", "wrong_languages", "wrong_keywords"} <= told
    in_shell = "".join(text_of(REPO / "shell" / name) for name in ("ai.py", "ai_captions.py", "this_computer.py"))
    assert [code for code in told if f'"{code}"' not in in_shell + program] == []


def test_the_limits_of_the_captions_in_the_documents_are_the_limits_of_vcstage():
    minutes, quiet = f"{ai_captions.LIMIT_SECONDS // 60} 分鐘", f"{ai_captions.NO_WORDS_SECONDS // 60} 分鐘"
    comment = text_of(REPO / "stage" / "ai.js").split("\nconst ai =")[0]
    students, teacher = text_of(SETUP).split("\n## 給老師")
    for text in (comment, students):
        assert f"一次最多 {minutes}" in text and f"連續 {quiet}沒有新的字" in text
    assert f"最久到 {minutes}的上限" in teacher
    assert f"最多等 {ai_captions.STOP_SECONDS:.0f} 秒" in comment and f"{ai_captions.START_SECONDS:.0f} 秒還不能開始" in comment
    assert f"1 到 {ai_captions.MOST_LANGUAGES} 個" in comment
    assert f"最多 {ai_captions.MOST_KEYWORDS} 個，每一個最多 {ai_captions.LONGEST_KEYWORD} 字" in comment


@pytest.mark.parametrize("path", [SETUP, REPO / ".env.example", REPO / "shell" / "env_key.py", REPO / "stage" / "ai.js",
                                  SKILL / "SKILL.md", SKILL / "references" / "voice-and-decisions.md"],
                         ids=lambda path: path.name)
def test_no_document_has_the_list_without_the_live_functions(path):
    text = text_of(path)
    assert "即時字幕" in text and "即時通話" in text and "即時口譯" in text
    assert re.findall(r"朗讀(?:、|, )語音輸入(?:(?:、|, )即時字幕)?(?:(?:、|, )即時通話)?(?:和| and )決策|(?:這|用|^)[三四五]種(?:功能|都| AI|不能用)",
                      text, re.MULTILINE) == []


def test_the_teacher_reads_which_model_to_open_and_the_price():
    teacher = text_of(SETUP).split("\n## 給老師")[1]
    line = next(line for line in teacher.splitlines() if "openai@gpt-live-transcribe" in line)
    assert "「即時字幕」" in line and "排第一個" in line
    assert "US$0.017（2026-12-26 的價格）" in teacher


# --- 即時通話 in the documents. The explanation in ai.js is in test_ai_call_words.py


VOICE = SKILL / "references" / "voice-and-decisions.md"


def part_of(path, heading):
    return text_of(path).split(f"\n{heading}\n")[1].split("\n#")[0]


def line_with(text, *words):
    [line] = [line for line in text.splitlines() if all(word in line for word in words)]
    return line


def test_the_skill_says_when_to_use_a_call_and_when_to_ask_an_agent():
    choice = part_of(VOICE, "## 用哪一種")
    assert "`ai.call`" in line_with(choice, "- ", "**用聲音**")
    assert "`agent.ask`" in line_with(choice, "- ", "**打字**")


def test_a_tool_that_deletes_is_not_for_a_call():
    rule = line_with(part_of(VOICE, "### 即時通話的工具"), "刪除或大量修改資料的工具，不給通話用")
    assert all(reason in rule for reason in ("聽錯", "救不回來", "複誦", "VCStage 不檢查"))
    protected = text_of(SKILL / "SKILL.md").split("**保護學生的規則**")[1].split("\n### ")[0]
    kept = line_with(protected, "刪除或大量修改資料的工具")   # README cannot take it away
    assert all(words in kept for words in ("即時通話", "聽錯", "救不回來", "VCStage 不檢查"))


def test_the_skill_has_the_rules_of_a_call():
    rules, tools = part_of(VOICE, "## 規則"), part_of(VOICE, "### 即時通話的工具")
    assert "即時通話" in line_with(rules, "使用者做了動作才呼叫", "掛斷", "重撥")
    assert "`ai.stopCall()`" in line_with(rules, "等待時也要能按")
    assert all(words in line_with(rules, "  - 即時通話") for words in ("聲音會送到 AI 服務", "這是 AI 的聲音", "建議戴耳機"))
    assert "`busy`" in line_with(rules, "**即時通話、即時字幕、即時口譯和語音輸入")
    assert "重畫" in line_with(tools, "`db.watch`")
    assert "通話就結束" in line_with(tools, "`stage/`", "重新整理")


def test_the_skill_says_how_the_ai_of_a_call_speaks_another_language():
    language = part_of(VOICE, "### 即時通話的語言")
    said = line_with(language, "AI 平常說台灣中文")
    assert all(words in said for words in ("`instructions`", "明白寫", "請用英文和我聊天", "「你是英文老師」", "不算"))
    assert "不用寫 `languages`" in line_with(language, "- 英文會話")
    japanese = line_with(language, "- 日文會話還要寫")
    assert all(words in japanese for words in ('`languages: ["ja", "zh-tw"]`', "漏寫", "漢字可能被改壞"))
    assert ai_captions.read_languages(["ja", "zh-tw"]) and not ai_captions.is_for_taiwan(["ja", "zh-tw"])
    assert "`instructions`" in line_with(language, "通話中", "換語言")
    assert "`wrong_languages`" in language


def test_the_skill_says_when_the_words_of_a_call_are_not_converted():
    line = line_with(part_of(VOICE, "### 即時通話"), "雙方的字轉成台灣繁體")
    assert all(words in line for words in ("`languages`", "不轉", "簡體字"))


def test_the_student_reads_how_to_ask_for_another_language_in_a_call():
    call = part_of(SETUP, "### 使用即時通話")
    line = line_with(call, "平常說台灣中文")
    assert all(words in line for words in ("別的語言", "告訴 Coding Agent", "英文"))
    assert all(words in line_with(call, "- 日文會話") for words in ("設定語言", "沒有設定時", "可能被改壞", "簡體字"))


def test_the_skill_has_the_call_in_the_part_about_the_key():
    key = part_of(VOICE, "## 課堂金鑰")
    assert "六種功能都要用課堂金鑰" in key and "不要寫進網頁" in key
    assert "即時字幕、即時通話和即時口譯用老師開放的第一個 OpenAI 模型" in line_with(key, "`not_open`")


def minutes(router_code, function=ai_call):
    return re.search(r"\d+ 分鐘", function.ENTRY.router_codes[router_code][1])[0]


def test_the_student_reads_how_a_call_works():
    call = part_of(SETUP, "### 使用即時通話")
    ends = line_with(call, "自己掛斷")
    assert f"一次最多 {minutes('voice_conversation_time_limit')}" in ends
    assert f"連續 {minutes('voice_conversation_idle')}沒有人說話" in ends and "下課" in ends
    assert "再按一次" in line_with(call, "斷線")
    assert "建議戴耳機" in call and "只有開這個專案的電腦能用" in call
    log = line_with(call, "老師開了對話紀錄")
    assert all(words in log for words in ("可能看得到", "雙方說的話", "工具填的值和結果"))


def test_the_numbers_of_a_call_in_the_skill_are_the_numbers_of_vcstage():
    text = text_of(VOICE)
    assert f"最多 {minutes('voice_conversation_time_limit')}" in line_with(text, "- ", "**用聲音**")
    assert f"{ai_call_tools.PAGE_SECONDS} 秒" in part_of(VOICE, "### 即時通話的工具")


def test_the_teacher_reads_which_model_to_open_for_a_call_and_the_price():
    teacher = text_of(SETUP).split("\n## 給老師")[1]
    line = line_with(teacher, "`openai@gpt-realtime-2.1-mini`")
    assert "「語音對話（Realtime）」" in line and "排第一個" in line
    price = line_with(teacher, "即時通話", "US$")
    assert all(words in price for words in ("30 個人各用 15 分鐘，約 US$10", "實際可能更高", "2026-12-26 的估計"))


# --- 即時口譯 in the documents. The explanation in ai.js is in test_ai_interpret_words.py


NOTICE = "聲音會送到 AI 服務翻譯。翻譯是 AI 語音，會模仿說話的人的語氣。"
INTERPRET_LIMIT, INTERPRET_QUIET = (minutes(f"realtime_translation_{code}", ai_interpret) for code in ("time_limit", "idle"))


def test_the_skill_says_when_to_use_each_function_that_hears_a_person():
    choice = part_of(VOICE, "## 用哪一種")
    assert "`ai.interpret`" in line_with(choice, "| ", "即時口譯")
    assert "語音輸入" in line_with(choice, "- ", "**放進輸入框**")
    assert "即時字幕" in line_with(choice, "- ", "**一直顯示**")
    other = line_with(choice, "- ", "**別的語言**")
    assert "`ai.interpret`" in other and f"最多 {INTERPRET_LIMIT}" in other
    assert "即時通話" in line_with(choice, "- ", "**用聲音**") and "即時口譯只翻譯，不會回答" in choice


def test_the_skill_has_the_rules_of_an_interpretation():
    rules = part_of(VOICE, "## 規則")
    assert "即時口譯" in line_with(rules, "使用者做了動作才呼叫", "自動停止", "不可以自己重新開始")
    assert "`ai.stopInterpreting()`" in line_with(rules, "等待時也要能按")
    assert "即時口譯" in line_with(rules, "`finished` 的 `message`")
    assert all(words in line_with(rules, "  - 即時口譯") for words in (NOTICE, "正在口譯", "戴耳機"))
    assert all(words in line_with(rules, "即時口譯", "使用者按了才存") for words in ("VCStage 不存聲音和文字", "「存起來」", "資料庫"))
    assert "`busy`" in line_with(rules, "**即時通話、即時字幕、即時口譯和語音輸入不可以同時用**")
    assert "即時口譯" in line_with(rules, "不可以朗讀", "`busy`")
    assert "先停止" in line_with(rules, "**即時口譯一次一個方向")


def test_the_example_has_the_text_of_the_skill_next_to_the_button():
    assert NOTICE in text_of(REPO / "stage" / "ai.js")


def test_the_student_reads_how_an_interpretation_works():
    interpret = part_of(SETUP, "### 使用即時口譯")
    ends = line_with(interpret, "它會自己停")
    assert f"一次最多 {INTERPRET_LIMIT}" in ends and f"連續 {INTERPRET_QUIET}沒有新的譯文" in ends and "下課" in ends
    assert "再按一次" in line_with(interpret, "斷線")
    assert "戴耳機" in line_with(interpret, "聽的人")
    assert "只有開這個專案的電腦能用" in interpret
    assert all(words in line_with(interpret, "老師開了對話紀錄") for words in ("可能看得到譯文", "打開原文", "也看得到原文"))
    assert "簡體" in line_with(interpret, "Windows ARM", "Python 是 3.15 以上")
    assert "VCStage 不存聲音和文字" in interpret


def test_the_student_reads_about_each_language():
    line = line_with(part_of(SETUP, "### 使用即時口譯"), "平常翻成英文")
    assert [name for name in ai_interpret.LANGUAGES.values() if name not in line] == []


def test_the_teacher_reads_which_model_to_open_for_an_interpretation_and_the_price():
    teacher = text_of(SETUP).split("\n## 給老師")[1]
    line = line_with(teacher, "`openai@gpt-realtime-translate`")
    assert "「即時口譯」" in line and "排第一個" in line
    price = line_with(teacher, "即時口譯", "US$")
    assert all(words in price for words in ("每分鐘約 US$0.034", "安靜", "打開原文時，每分鐘多約 US$0.017", "2026-12-26 的價格"))


@pytest.mark.parametrize("path", [SETUP, REPO / ".env.example", REPO / "stage" / "ai.js", *FILES], ids=lambda path: path.name)
def test_no_document_has_a_key(path):
    assert re.findall(r"VCR_API_KEY[ \t]*=[ \t]*[\w-]+|Bearer +\S+|\bsk-\w+", text_of(path)) == []


# --- the Skills of the PEAS agents in the documents (docs/adr/0019)
PEAS = SKILL / "references" / "peas-agent.md"


def example_of_a_skill():
    return re.search(r"```markdown\n(---\n.*?)```", part_of(PEAS, "## Skill"), re.DOTALL)[1]


def read_skill(project, text):
    file = project / ".peas" / "skills" / "check-order" / "SKILL.md"
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(text, encoding="utf-8")
    return peas_skills.read(project)


def test_the_example_of_a_skill_works_also_with_a_sign_that_starts_a_comment(tmp_path):
    example = example_of_a_skill()
    [skill] = read_skill(tmp_path, example).usable
    assert skill.description.endswith("時用。") and skill.always is None
    assert "`.peas/skills/check-order/" in example.split("---")[2]   # an attached file has its full path
    [skill] = read_skill(tmp_path, example.replace("時用。", "時用，例如 #3 和 a: b")).usable
    assert skill.description.endswith("例如 #3 和 a: b")
    [skill] = read_skill(tmp_path, "---\ndescription: 檢查訂單，例如 #3\n---\n").usable   # the trap in the skill
    assert skill.description == "檢查訂單，例如"
    assert all(words in line_with(part_of(PEAS, "## Skill"), "`#`") for words in ("`>-`", "引號", "不見"))


def test_the_skill_says_where_a_skill_is_and_how_to_write_it():
    told = part_of(PEAS, "## Skill")
    assert f"`{peas_skills.FOLDER}/<名字>/SKILL.md`" in told
    assert "什麼時候用" in line_with(told, "- **`description`")
    assert "完整路徑" in line_with(told, "- **附的檔案")
    assert "每則訊息" in line_with(told, "- **`always: true`")
    assert "`.agents/skills/`" in line_with(told, "搬到")
    assert all(words in line_with(told, "請學生看") for words in ("「Skill：」", "「工具」", "不能用"))
    assert "密碼" in told and "個人資料" in told
    assert "執行指令" in line_with(told, "不會打開工具")


def test_the_main_file_leads_to_the_part_about_skills():
    rules = text_of(SKILL / "SKILL.md")
    assert peas_skills.FOLDER in rules.split("\n---\n")[0]   # the description: when an agent opens this skill
    assert peas_skills.FOLDER in line_with(rules, "| `references/peas-agent.md` |")
    assert peas_skills.FOLDER in line_with(rules, "- **PEAS agent**")   # it can have read_file for this folder only


def test_the_student_reads_how_to_give_the_agents_a_skill():
    told = part_of(SETUP, "### 給 PEAS agent 加 Skill")
    assert f"`{peas_skills.FOLDER}/`" in told and "不用勾" in told
    assert f"`{peas_skills.FOLDER}/<名字>/SKILL.md`" in line_with(told, "**請 Coding Agent 做**")
    assert all(words in line_with(told, "「Skill：」") for words in ("「工具」", "「不能用」", "原因"))
    assert "別人寫的 Skill，先看過再放進去" in told
    assert "個人資料" in line_with(told, "不要放密碼")
    assert "自己勾「執行指令」" in told
    assert "老師的額度" in line_with(told, "`always: true`")
    assert line_with(part_of(SETUP, "## 資料夾"), f"{peas_skills.FOLDER}/")


def test_the_words_about_the_skill_line_are_the_words_of_the_window():
    window = text_of(REPO / "shell" / "static" / "agent-window" / "peas-tools.js")
    assert '"Skill"), "："' in window and "不能用：" in window and '"工具"' in window


# --- the 參考資料 of the PEAS agents in the documents (docs/adr/0020)
DOCS = "/".join(peas_docs.PLACE) + "/"


@pytest.mark.parametrize("path, heading", [(SETUP, "### 給 PEAS agent 加參考資料"), (PEAS, "## 參考資料")], ids=["student", "Coding Agent"])
def test_the_place_the_kinds_and_the_limits_of_the_reference_files_are_the_ones_of_vcstage(path, heading):
    told = part_of(path, heading)
    assert f"`{DOCS}`" in told and "不用勾" in told and "下一則訊息" in told and "資料夾時" in told
    kinds = line_with(told, "`.docx`")
    assert re.findall(r"`(\.\w+)`", kinds) == list(peas_docs.KINDS)
    assert all(words in kinds for words in (f"{peas_docs.MOST_MB} MB", f"{peas_docs.MOST_CHARACTERS:,} 字", f"最多 {peas_docs.MOST_FILES} 份"))
    assert all(words in told for words in ("掃描的 PDF", "UTF-8", "有密碼", "個人資料", "會進 git", "commit 裡還有", "先看過", "「不能用」", "「加檔案」", "字詞找"))


def test_the_student_reads_how_to_use_the_reference_files():
    told = part_of(SETUP, "### 給 PEAS agent 加參考資料")
    assert "不用按「儲存」" in line_with(told, "- **加檔案**")
    assert "Big5" in line_with(told, "- **不能用的檔案**")
    assert "換一個說法" in told and "表格" in line_with(told, "`.docx`")
    assert "直接放在這裡" in line_with(text_of(SETUP), f"{DOCS}  ")
    assert "參考資料" in line_with(text_of(SETUP), "兩種都不會改你的")


def test_the_coding_agent_reads_when_to_use_a_reference_file_and_what_comes_after():
    told, rules = part_of(PEAS, "## 參考資料"), text_of(SKILL / "SKILL.md")
    assert f"`{DOCS}`" in line_with(told, "| 照一份文件回答")
    assert peas_skills.FOLDER in line_with(told, "| 照固定的步驟") and "app.db" in line_with(told, "| 網頁會顯示")
    assert "視窗" in line_with(told, "請學生看") and "commit" in line_with(told, "2. 提醒學生")
    assert "先問學生" in line_with(told, "同名")
    assert DOCS in rules.split("\n---\n")[0] and DOCS in line_with(rules, "| `references/peas-agent.md` |")
    assert all(f"`{tool}`" in line_with(rules, "- **PEAS agent**") for tool in (peas_docs.SEARCH, peas_docs.READ))
    assert DOCS in line_with(text_of(SKILL / "references" / "update-vcstage.md"), "範本檔案是老師會更新的檔案")
