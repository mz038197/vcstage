"""The Session list and the 對話記錄 come from the platform (docs/adr/0002).

The event shapes below are copied from a real Session (App 74, 2026-12-07), with shorter texts.
"""

from shell.mitac import AFTER_STOP_NOTE, AFTER_STOP_PREFIX, chat_history, session_list


def user(text):
    return {"author": "user", "content": {"role": "user", "parts": [{"text": text}]}}


def agent(*parts):
    return {"author": "my_agent", "content": {"role": "model", "parts": list(parts)}}


END = {"author": "my_agent"}   # the last event of a reply has no content


def test_a_plain_turn_gives_one_user_and_one_agent_message():
    events = [user("你有哪些工具呢"), agent({"text": "我有搜尋工具。"}), END]
    assert chat_history(events) == [
        {"role": "user", "text": "你有哪些工具呢"},
        {"role": "agent", "text": "我有搜尋工具。"},
    ]


def test_thoughts_and_tool_calls_and_tool_results_are_not_shown():
    tool_result = {"author": "my_agent",   # role "user", but the agent wrote it
                   "content": {"role": "user", "parts": [{"functionResponse": {"name": "web_search", "response": {}}}]}}
    events = [
        user("今天的新聞？"),
        agent({"text": "Use", "thought": True}, {"functionCall": {"name": "web_search", "args": {}}}),
        tool_result,
        agent({"text": "我想一下", "thought": True}, {"text": "今天的頭條是……"}),
        END,
    ]
    assert chat_history(events) == [
        {"role": "user", "text": "今天的新聞？"},
        {"role": "agent", "text": "今天的頭條是……"},
    ]


def test_agent_texts_of_one_reply_become_one_message():
    events = [user("hi"), agent({"text": "先查一下。"}, {"functionCall": {"name": "x"}}),
              agent({"text": "查好了。"}), END]
    assert chat_history(events)[1] == {"role": "agent", "text": "先查一下。\n\n查好了。"}


def test_an_empty_session_has_no_messages():
    assert chat_history([]) == []


def test_the_note_in_the_old_two_part_format_is_not_shown():
    note_turn = {"author": "user",
                 "content": {"role": "user", "parts": [{"text": AFTER_STOP_NOTE}, {"text": "暗號是什麼"}]}}
    assert chat_history([note_turn, agent({"text": "暗號是 42。"}), END]) == [
        {"role": "user", "text": "暗號是什麼"},
        {"role": "agent", "text": "暗號是 42。"},
    ]


def test_the_note_in_front_of_the_student_text_is_not_shown():
    events = [user(AFTER_STOP_PREFIX + "繼續"), agent({"text": "好的。"}), END]
    assert chat_history(events)[0] == {"role": "user", "text": "繼續"}


def test_a_student_text_that_quotes_part_of_the_note_stays_as_it_is():
    quote = "（系統提示：使用者按了停止，中斷了上面所有還沒有回答完的問題\n\n這是什麼意思？"
    assert chat_history([user(quote), END]) == [{"role": "user", "text": quote}]


def test_the_session_list_is_newest_first_with_short_fields():
    raw = [{"id": "a", "sessionName": "舊的", "lastUpdateTime": 1.0, "events": []},
           {"id": "b", "sessionName": "新的", "lastUpdateTime": 2.0, "events": []}]
    assert session_list(raw) == [{"id": "b", "name": "新的", "updated": 2.0},
                                 {"id": "a", "name": "舊的", "updated": 1.0}]


def test_a_session_without_a_name_shows_its_id():
    assert session_list([{"id": "x1"}]) == [{"id": "x1", "name": "x1", "updated": 0}]
