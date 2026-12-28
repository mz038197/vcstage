"""The example page 「問 agent 範例」 in the left menu (docs/design/page-question.md, section 8)."""

import re

from clients import this_computer


def menu():
    return this_computer().get("/stage/pages.json").json()


def test_the_stage_is_still_the_first_page():
    assert menu()[0] == {"title": "舞台", "file": "index.html", "icon": "home"}


def test_the_menu_has_the_example_page_and_it_opens():
    page, = [page for page in menu() if page["title"] == "問 agent 範例"]
    response = this_computer().get("/stage/" + page["file"])
    assert response.status_code == 200
    assert "<title>問 agent 範例</title>" in response.text


def test_each_example_of_agent_js_names_its_agent():
    calls = re.findall(r"agent\.ask\(.*", this_computer().get("/stage/agent.js").text)
    assert len(calls) >= 2
    for call in calls:
        assert re.search(r'\{ agent: "[^"]+"(, images: [^}]+)? \}', call), call


def test_the_example_page_says_that_a_page_of_the_student_needs_a_name():
    text = this_computer().get("/stage/agent-example.html").text
    assert "這是範例，所以沒有寫名字。你的網頁一定要寫名字" in text
    assert "預設 agent" not in text
