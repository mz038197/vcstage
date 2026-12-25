"""Which 課堂金鑰 and which model 朗讀, 語音輸入 and 決策 use (docs/adr/0012 and 0014). Only the HTTP entries of VCStage are
used. The router is a local fake with the models of a class session.
"""

import time

import pytest
from clients import this_computer
from fake_router import GOOGLE_SPEECH, KEY, ROUTER_TEXT, router, write_key  # noqa: F401 (router is a fixture)
from fake_router_oauth import LINKED_KEY
from test_ai_speak import SOUND
from test_link_router import student  # noqa: F401 (a fixture)
from window_project import folder  # noqa: F401 (a fixture)

DECISION = {"answers": {"answer": {"type": "noul", "noul": 0.9}}}
STEP_3 = "第 3 步的 vans-mcp 按「連結」"
FIRST = {"speak": GOOGLE_SPEECH, "listen": "openai@fake-listen-1", "decide": "openrouter@fake/decide-1"}
SHELF = {"speak": "/v1/audio/speech", "listen": "/v1/audio/transcriptions", "decide": "/v1/decisions"}
each_function = pytest.mark.parametrize("name", list(FIRST))


def use(router, name):  # noqa: F811
    """One call of a page. The answer of the router fits the function."""
    browser = this_computer()
    if name == "speak":
        router.answers(SOUND, content_type="audio/wav")
        return browser.post("/api/ai/speak", json={"text": "歡迎"})
    if name == "listen":
        router.answers({"text": "一杯紅茶"})
        return browser.post("/api/ai/listen", content=b"a recording", headers={"Content-Type": "audio/webm"})
    router.answers(DECISION)
    return browser.post("/api/ai/decide", json={"text": "幾點開門？", "kind": "yes_no", "question": "這是問題嗎？"})


def error(response):
    return response.status_code, response.json()["code"], response.json()["error"]


def choose(folder, source):  # noqa: F811
    (folder / "agent-source.json").write_text(f'{{"source": "{source}"}}', encoding="utf-8")


# --- the key


@each_function
def test_with_peas_the_linked_key_goes_first(student, router, name):  # noqa: F811
    student.links()
    router.received.clear()
    write_key("")
    assert use(router, name).status_code == 200
    write_key()
    assert use(router, name).status_code == 200
    assert router.keys == [LINKED_KEY, LINKED_KEY]


@each_function
def test_with_peas_and_no_link_the_key_of_env_works(student, router, name):  # noqa: F811
    assert use(router, name).status_code == 200
    assert router.keys == [KEY]


@each_function
def test_with_agent_builder_a_link_from_before_does_not_count(student, router, folder, name):  # noqa: F811
    student.links()
    router.received.clear()
    choose(folder, "agent_builder")
    assert use(router, name).status_code == 200
    write_key("")
    status, code, text = error(use(router, name))
    assert (status, code) == (400, "key_missing") and ".env" in text
    assert router.keys == [KEY]


@each_function
def test_a_linked_key_that_stopped_gives_way_to_env_in_the_same_call(student, router, name):  # noqa: F811
    student.links()
    router.received.clear()
    router.oauth.usable = False
    assert use(router, name).status_code == 200
    assert use(router, name).status_code == 200
    assert router.keys == [LINKED_KEY, KEY, KEY]   # the second call knows it
    assert student.state() == "expired"


def test_a_linked_key_after_its_time_is_not_sent(student, router):  # noqa: F811
    router.oauth.expires_in = 0
    student.links()
    router.received.clear()
    assert use(router, "decide").status_code == 200
    assert router.keys == [KEY]


def test_after_a_revoke_the_key_of_env_works(student, router):  # noqa: F811
    student.links()
    student.revoke()
    router.received.clear()
    assert use(router, "decide").status_code == 200
    assert router.keys == [KEY]


@pytest.mark.parametrize("linked", [False, True])
@pytest.mark.parametrize("in_env", ["", "fake-old-key"])
def test_with_peas_and_no_key_that_works_the_student_goes_to_step_3(student, router, linked, in_env):  # noqa: F811
    if linked:
        student.links()
        router.oauth.usable = False
    router.dead_keys = {in_env}
    write_key(in_env)
    status, code, text = error(use(router, "decide"))
    assert (status, code) == ((401, "key_rejected") if in_env else (400, "key_missing"))
    assert STEP_3 in text and ("不能用了" in text) == linked


def test_a_refusal_that_is_not_about_the_key_does_not_change_the_key(student, router):  # noqa: F811
    student.links()
    router.received.clear()
    router.shelves["/v1/decisions"] = []
    assert error(use(router, "decide"))[:2] == (403, "not_open")
    assert router.keys == [LINKED_KEY] and student.state() == "ok"


# --- the model


@pytest.mark.parametrize("source", ["agent_builder", "peas"])
@each_function
def test_for_automatic_the_model_is_vcr_auto_and_no_list_is_asked(router, folder, name, source):  # noqa: F811
    choose(folder, source)
    write_key()
    assert use(router, name).status_code == 200
    assert use(router, name).status_code == 200
    assert (router.models, router.lists_asked) == (["vcr-auto"] * 2, [])


@pytest.mark.parametrize("source", ["agent_builder", "peas"])
@each_function
def test_for_picked_models_each_function_uses_a_model_of_its_own_list(router, folder, name, source):  # noqa: F811
    choose(folder, source)
    write_key()
    router.picked = True
    assert use(router, name).status_code == 200
    assert router.models == ["vcr-auto", FIRST[name]]
    asked, = router.lists_asked
    assert (asked.path, asked.headers["authorization"]) == (f"{SHELF[name]}/models", f"Bearer {KEY}")
    assert use(router, name).status_code == 200   # the second call knows the model
    assert router.models[2:] == [FIRST[name]] and len(router.lists_asked) == 1


def test_for_picked_models_the_linked_key_also_asks_for_the_list(student, router):  # noqa: F811
    student.links()
    router.received.clear()
    router.picked = True
    assert use(router, "listen").status_code == 200
    assert router.keys == [LINKED_KEY] * 2
    assert router.lists_asked[0].headers["authorization"] == f"Bearer {LINKED_KEY}"


@each_function
def test_a_change_of_the_teacher_counts_for_the_next_call(router, name):  # noqa: F811
    for router.picked in (True, False, True):
        assert use(router, name).status_code == 200
        assert router.models[-1] == (FIRST[name] if router.picked else "vcr-auto")


def test_a_model_that_the_teacher_takes_away_gives_way_to_the_next_one(router):  # noqa: F811
    router.picked = True
    use(router, "decide")
    del router.shelves[SHELF["decide"]][0]
    assert use(router, "decide").status_code == 200
    assert router.models[-1] == "openrouter@fake/decide-2"


def test_a_new_first_model_counts_after_a_minute(router, monkeypatch):  # noqa: F811
    router.picked = True
    use(router, "decide")
    router.shelves[SHELF["decide"]].reverse()
    use(router, "decide")
    assert router.models[-1] == "openrouter@fake/decide-1"
    now = time.monotonic()
    monkeypatch.setattr(time, "monotonic", lambda: now + 61)
    router.received.clear()
    assert use(router, "decide").status_code == 200
    assert router.models == ["openrouter@fake/decide-2"]   # without vcr-auto before it
    router.picked = False
    monkeypatch.setattr(time, "monotonic", lambda: now + 200)
    assert use(router, "decide").status_code == 200
    assert router.models[1:] == ["vcr-auto"]


def test_another_key_can_belong_to_another_class_session(router):  # noqa: F811
    router.picked = True
    use(router, "decide")
    write_key("fake-classroom-key-2")
    router.picked = False
    assert use(router, "decide").status_code == 200
    assert router.models[-2:] == [FIRST["decide"], "vcr-auto"]


def test_speech_without_the_google_model_says_why(router):  # noqa: F811
    router.picked = True
    router.shelves[SHELF["speak"]] = ["openai@fake-speech"]
    status, code, text = error(use(router, "speak"))
    assert (status, code) == (403, "not_open")
    assert "朗讀" in text and "學生自選" in text and GOOGLE_SPEECH in text and "老師" in text
    assert router.models == ["vcr-auto"]   # no other model
    router.shelves[SHELF["speak"]].append(GOOGLE_SPEECH)
    assert use(router, "speak").status_code == 200   # the refusal is not kept


@pytest.mark.parametrize("picked", [False, True])
@each_function
def test_a_function_without_a_model_is_not_open(router, name, picked):  # noqa: F811
    router.picked, router.shelves[SHELF[name]] = picked, []
    assert error(use(router, name)) == (403, "not_open", "老師還沒開放這個功能，請問老師。")


def test_when_the_shelf_gets_empty_later_the_function_is_not_open(router, monkeypatch):  # noqa: F811
    router.picked = True
    use(router, "decide")
    router.shelves[SHELF["decide"]] = []
    assert error(use(router, "decide"))[:2] == (403, "not_open")
    now = time.monotonic()
    monkeypatch.setattr(time, "monotonic", lambda: now + 61)   # VCStage asks for the list first, and it is empty
    assert error(use(router, "decide"))[:2] == (403, "not_open")


@pytest.mark.parametrize("status, body, code", [
    (200, {"data": "text"}, "failed"), (200, [], "failed"), (200, {"data": [{"name": ROUTER_TEXT}]}, "failed"),
    (200, {"data": [{"id": 5}]}, "failed"), (500, {"error": ROUTER_TEXT}, "failed"),
    (503, {"error": {"code": "upstream_busy", "message": ROUTER_TEXT}}, "too_many"),
])
def test_a_list_that_cannot_be_read_is_a_failure(router, status, body, code):  # noqa: F811
    router.picked, router.list_answer = True, (status, body)
    response = use(router, "decide")
    assert error(response)[1] == code and ROUTER_TEXT not in response.text
    assert router.models == ["vcr-auto"]


# --- the key stays secret


def test_no_key_is_in_an_answer_a_log_or_an_error(student, router, capfd, caplog):  # noqa: F811
    caplog.set_level("DEBUG")
    student.links()
    router.picked = True
    texts = []

    def use_all(expected):
        for name in FIRST:
            response = use(router, name)
            texts.append(response.text)
            assert (response.json()["code"] if response.status_code != 200 else "ok") == expected

    # The lists that do not work come first: after a good one, VCStage knows the model and does not ask again.
    both = f"{LINKED_KEY} {KEY}"
    for router.list_answer, code in [((200, {"data": both}), "failed"), ((500, {"error": both}), "failed"),
                                     ((401, {"error": both}), "key_rejected")]:
        use_all(code)
    student.links()
    router.list_answer = None
    use_all("ok")
    router.oauth.usable = False
    router.dead_keys = {KEY}
    use_all("key_rejected")
    said = "".join([*texts, *capfd.readouterr(), caplog.text])
    assert LINKED_KEY not in said and KEY not in said
