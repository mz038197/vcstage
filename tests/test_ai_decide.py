"""POST /api/ai/decide: 決策, a question about a text with an answer in a fixed form (docs/adr/0012).

The router is a local fake. The answers have the form of the public documentation of the provider:
https://openrouter.ai/docs/guides/features/decisions-schema.md and https://docs.typesafe.ai/primitives/score
"""

import threading

import pytest
from clients import another_computer, this_computer
from fake_router import KEY, ROUTER_TEXT, router  # noqa: F401 (router is a fixture)

from shell import ai, server

TEXT = "請問幾點開門？"


def decide(kind="yes_no", text=TEXT, question="這是問題嗎？", browser=None, **more):
    return (browser or this_computer()).post("/api/ai/decide",
                                             json={"text": text, "kind": kind, "question": question, **more})


def gives(router, **answer):  # noqa: F811
    """The router answers the one question of the next requests with this."""
    router.answers({"model": "typesafe/jev", "answers": {"answer": answer}, "usage": {"input_tokens": 9}})


def error(response):
    assert set(response.json()) == {"error", "code"}
    return response.status_code, response.json()["code"], response.json()["error"]


@pytest.mark.parametrize("p, answer, confidence", [(0.91, True, 0.82), (0.5, True, 0), (0.49, False, 0.02),
                                                   (0, False, 1), (1, True, 1)])
def test_yes_or_no_comes_from_the_probability_of_yes(router, p, answer, confidence):  # noqa: F811
    gives(router, type="noul", noul=p)
    response = decide()
    assert (response.status_code, response.json()) == (200, {"answer": answer,
                                                             "confidence": pytest.approx(confidence)})
    request, = router.received
    assert (request.path, request.headers["authorization"]) == ("/v1/decisions", f"Bearer {KEY}")
    assert request.json == {"model": "vcr-auto", "state": TEXT,
                            "questions": {"answer": {"type": "noul", "instructions": "這是問題嗎？"}}}


KINDS = ["問題", "稱讚", "抱怨"]
LEVELS = ["不急", "有點急", "很急"]   # the levels 0, 1 and 2 of the router


def choose(**more):
    return decide("choose", question="這是哪一種留言？", **{"options": KINDS, **more})


def score(**more):
    return decide("score", question="有多急？", **{"levels": LEVELS, **more})


def test_choose_gives_one_of_the_options(router):  # noqa: F811
    gives(router, type="choice", choice="抱怨", confidence=0.7, probabilities={"問題": 0.1, "稱讚": 0.1, "抱怨": 0.8})
    assert choose().json() == {"answer": "抱怨", "confidence": 0.7}
    request, = router.received
    assert request.json == {"model": "vcr-auto", "state": TEXT, "questions": {"answer": {
        "type": "choice", "instructions": "這是哪一種留言？", "criteria": {"問題": "問題", "稱讚": "稱讚", "抱怨": "抱怨"}}}}


@pytest.mark.parametrize("number, level", [(0, "不急"), (0.49, "不急"), (0.5, "有點急"), (1.49, "有點急"),
                                           (1.5, "很急"), (2, "很急"), (2.0000000000000004, "很急")])
def test_score_gives_the_nearest_level_in_the_words_of_the_student(router, number, level):  # noqa: F811
    gives(router, type="score", score=number, confidence=0.6, probabilities={"0": 0.2, "1": 0.2, "2": 0.6},
          legend={"0": "A", "1": "B", "2": "C"})
    assert score().json() == {"answer": level, "confidence": 0.6}
    request, = router.received
    assert request.json == {"model": "vcr-auto", "state": TEXT, "questions": {"answer": {
        "type": "score", "instructions": "有多急？", "criteria": LEVELS}}}


@pytest.mark.parametrize("more, confidence", [
    ({"confidence": None, "probabilities": {"稱讚": 0.8, "1": 0.8}}, 0.8),
    ({"probabilities": {"稱讚": 0.8, "1": 0.8}}, 0.8),
    ({"confidence": 0, "probabilities": {"稱讚": 0.8, "1": 0.8}}, 0),
    ({"probabilities": {"問題": 0.8, "0": 0.8}}, 0), ({"probabilities": None}, 0), ({}, 0)])
def test_without_confidence_the_probability_of_the_answer_counts_and_then_0(router, more, confidence):  # noqa: F811
    gives(router, type="choice", choice="稱讚", **more)
    assert choose().json() == {"answer": "稱讚", "confidence": confidence}
    gives(router, type="score", score=1.2, **more)
    assert score().json() == {"answer": "有點急", "confidence": confidence}


# --- an answer that nobody can use is a failure, not a guess. The similar answers that pass are above.

NAN, INFINITE = float("nan"), float("inf")
NOT_0_TO_1 = [None, True, "0.9", [0.9], NAN, INFINITE, -0.1, 1.1, 10 ** 400]


def failed(response):
    assert error(response)[:2] == (502, "failed") and ROUTER_TEXT not in response.text


@pytest.mark.parametrize("p", NOT_0_TO_1)
def test_yes_or_no_needs_a_probability(router, p):  # noqa: F811
    gives(router, type="noul", noul=p)
    failed(decide())


@pytest.mark.parametrize("choice", [None, "其他", "問題 ", 0, True, ["問題"], {"問題": 1}])
def test_a_choice_that_the_page_did_not_send_is_a_failure(router, choice):  # noqa: F811
    gives(router, type="choice", choice=choice, confidence=0.9)
    failed(choose())


@pytest.mark.parametrize("number", [None, True, "1", "很急", [1], NAN, INFINITE, -0.1, 2.1, 10 ** 400])
def test_a_score_outside_the_levels_is_a_failure(router, number):  # noqa: F811
    gives(router, type="score", score=number, confidence=0.9)
    failed(score())


@pytest.mark.parametrize("wrong", NOT_0_TO_1[1:])
def test_a_wrong_confidence_or_probability_is_a_failure(router, wrong):  # noqa: F811
    for more in ({"confidence": wrong}, {"probabilities": {"稱讚": wrong, "1": wrong}}):
        gives(router, type="choice", choice="稱讚", **more)
        failed(choose())
        gives(router, type="score", score=1, **more)
        failed(score())


@pytest.mark.parametrize("probabilities", [[0.1, 0.8, 0.1], [], "", 0.8, False])
def test_probabilities_in_another_form_are_a_failure(router, probabilities):  # noqa: F811
    gives(router, type="choice", choice="稱讚", probabilities=probabilities)
    failed(choose())


@pytest.mark.parametrize("answer", [{}, {"type": "refusal"}, {"noul": 0.9}, {"type": "noul"},
                                    {"type": "choice", "choice": "問題", "noul": 0.9}])
def test_an_answer_of_another_type_is_a_failure(router, answer):  # noqa: F811
    gives(router, **answer)
    failed(decide())


@pytest.mark.parametrize("body", [b"", b"<html>" + ROUTER_TEXT.encode(), b"[" * 100_000, b"1" * 5000, [], None, {},
                                  {"answers": None}, {"answers": []}, {"answers": {}}, {"answers": {"answer": None}},
                                  {"answers": {"other": {"type": "noul", "noul": 0.9}}},
                                  {"error": {"message": ROUTER_TEXT}}])
def test_a_body_without_the_answer_is_a_failure(router, body):  # noqa: F811
    router.answers(body)
    failed(decide())


# --- what VCStage refuses by itself. The similar requests that pass are above.


@pytest.mark.parametrize("empty", ["", " \n　"])
def test_an_empty_text_or_question_is_refused(router, empty):  # noqa: F811
    assert error(decide(text=empty)) == (400, "empty_text", "沒有要判斷的文字。")
    assert error(decide(question=empty)) == (400, "empty_question", "沒有寫要問的問題。")
    assert router.received == []


@pytest.mark.parametrize("names, words", [
    (None, "至少要有 2 個"), ([], "至少要有 2 個"), (["問題"], "至少要有 2 個"), (["問題", " "], "空白"),
    (["問題", "稱讚", "問題"], "重複"), (["問題", "問題 "], "重複")])
def test_options_and_levels_must_be_two_different_texts(router, names, words):  # noqa: F811
    status, code, text = error(choose(options=names))
    assert (status, code) == (400, "wrong_options") and words in text and "選項" in text
    status, code, text = error(score(levels=names))
    assert (status, code) == (400, "wrong_levels") and words in text and "等級" in text
    assert router.received == []


def test_there_is_a_highest_number_of_options_and_levels(router):  # noqa: F811
    names = [f"第 {number} 個" for number in range(256)]
    gives(router, type="choice", choice=names[254])
    assert choose(options=names[:255]).json()["answer"] == names[254]
    assert error(choose(options=names)) == (400, "wrong_options", "選項太多了，最多 255 個。")
    gives(router, type="score", score=9)
    assert score(levels=names[:10]).json()["answer"] == names[9]
    assert error(score(levels=names[:11])) == (400, "wrong_levels", "等級太多了，最多 10 個。")
    assert len(router.received) == 2


def test_a_text_has_at_most_4000_characters(router):  # noqa: F811
    gives(router, type="noul", noul=1)
    assert decide(text="字" * 4000).status_code == 200
    assert error(decide(text="字" * 4001)) == (413, "too_long", "要判斷的文字太長了，最多 4000 字。")
    assert decide(question="問" * 4000).status_code == 200
    assert error(decide(question="問" * 4001))[:2] == (413, "too_long")
    assert error(choose(options=["問" * 2000, "題" * 2000]))[:2] == (413, "too_long")   # with the question
    assert len(router.received) == 2


@pytest.mark.parametrize("change", [{"text": 5}, {"text": None}, {"question": ["a"]}, {"question": None},
                                    {"kind": "noul"}, {"kind": None}, {"kind": ["score"]},
                                    {"kind": "choose", "options": "問題"}, {"kind": "choose", "options": {"a": "b"}},
                                    {"kind": "choose", "options": [1, 2]}, {"kind": "score", "levels": ["a", None]}])
def test_a_wrong_body_also_gets_an_error_with_a_code(router, change):  # noqa: F811
    sent = {"text": TEXT, "kind": "yes_no", "question": "這是問題嗎？", **change}
    assert error(this_computer().post("/api/ai/decide", json=sent))[:2] == (400, "bad_request")
    assert router.received == []


def test_another_computer_cannot_use_it(router):  # noqa: F811
    response = decide(browser=another_computer())
    assert (response.status_code, response.json()["code"]) == (403, "not_this_computer")
    assert "決策" in response.json()["error"]
    assert router.received == []


# --- the shared part (shell/ai.py), as this entry uses it. All failures of the router are in test_ai_speak.py.


@pytest.mark.parametrize("status, router_code, page_status, code", [
    (403, "decision_disabled", 403, "not_open"), (401, "api_key_expired", 401, "key_rejected"),
    (429, None, 429, "too_many"), (500, None, 502, "failed")])
def test_a_refusal_of_the_router_has_a_code_and_there_is_no_retry(router, status, router_code, page_status, code):  # noqa: F811
    router.refuses(status, router_code)
    response = decide()
    assert error(response)[:2] == (page_status, code) and ROUTER_TEXT not in response.text
    assert len(router.received) == 1


def test_a_second_one_is_busy_at_once_and_the_first_one_goes_on(router):  # noqa: F811
    gives(router, type="noul", noul=1)
    router.may_answer.clear()
    responses = []
    page = threading.Thread(target=lambda: responses.append(decide()))
    page.start()
    try:
        assert router.arrived.wait(5)
        assert error(decide())[:2] == (409, "busy")
    finally:
        router.may_answer.set()
        page.join(5)
    assert responses[0].json() == {"answer": True, "confidence": 1}
    assert decide().status_code == 200
    assert len(router.received) == 2


def test_the_wait_ends_after_60_seconds(router, monkeypatch):  # noqa: F811
    assert ai.TIME_LIMIT == 60
    monkeypatch.setattr(ai, "TIME_LIMIT", 0.5)
    router.may_answer.clear()
    assert error(decide())[:2] == (504, "time_limit")
    assert router.closed.wait(5)


def test_the_mock_mode_gives_a_fixed_answer_without_a_key_and_without_the_router(router, monkeypatch):  # noqa: F811
    monkeypatch.setattr(server, "MOCK", True)
    server.ENV_FILE.unlink()
    assert decide().json() == {"answer": True, "confidence": 0.9}
    assert choose().json() == {"answer": "問題", "confidence": 0.9}
    assert score().json() == {"answer": "不急", "confidence": 0.9}
    assert error(choose(options=[]))[1] == "wrong_options"
    assert router.received == []


# --- stage/ai.js


def test_the_page_gets_ai_js_with_the_rules_of_the_decisions():
    text = this_computer().get("/stage/ai.js").text
    assert all(words in text for words in ("ai.yesNo(", "ai.choose(", "ai.score(", "/api/ai/decide", "4000"))
