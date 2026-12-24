"""決策：對一段文字問一個問題，拿到固定形式的答案和把握（docs/adr/0012）。共用的部分在 ai.py。

問法和回覆的格式：https://openrouter.ai/docs/guides/features/decisions-schema.md
選項和等級的數量：https://docs.typesafe.ai/primitives/choice 和 https://docs.typesafe.ai/primitives/score
router 不檢查問法，也不檢查回覆，所以都在這裡檢查。
"""

from __future__ import annotations

import math
import threading
from pathlib import Path

from . import ai
from .ai import AiError

LIMIT = 4000   # 字。文字的上限，也是問題加上全部選項的上限
MOST_OPTIONS, MOST_LEVELS = 255, 10   # 模型最多收這麼多
KEY = "answer"   # 我們的問題在 questions 和 answers 裡的名字
ROUNDING = 1e-6   # 模型加總小數時的誤差
IN_PROGRESS = threading.Lock()


async def decide(request, env_file: Path, mock: bool) -> dict:
    """網頁送 {text, kind, question}，kind 是 choose 時加 options，是 score 時加 levels。回傳 {answer, confidence}。

    answer：yes_no 是 True 或 False，另外兩種是網頁送來的其中一個文字。confidence：把握，0 到 1。
    mock：模擬模式，不讀金鑰，也不連線。"""
    body = await ai.read_json(request)
    text, kind, question = body.get("text"), body.get("kind"), body.get("question")
    if not all(isinstance(value, str) for value in (text, kind, question)):
        raise AiError("bad_request")
    names = []
    if kind == "yes_no":
        asked, read, example = {"type": "noul"}, read_yes_no, True
    elif kind == "choose":
        names = read_names(body.get("options"), "選項", "wrong_options", MOST_OPTIONS)
        asked, read, example = {"type": "choice", "criteria": {name: name for name in names}}, read_choice, names[0]
    elif kind == "score":
        names = read_names(body.get("levels"), "等級", "wrong_levels", MOST_LEVELS)
        asked, read, example = {"type": "score", "criteria": names}, read_score, names[0]
    else:
        raise AiError("bad_request")
    if not text.strip():
        raise AiError("empty_text", "沒有要判斷的文字。")
    if not question.strip():
        raise AiError("empty_question", "沒有寫要問的問題。")
    if len(text) > LIMIT:
        raise AiError("too_long", f"要判斷的文字太長了，最多 {LIMIT} 字。")
    if len(question) + sum(map(len, names)) > LIMIT:
        raise AiError("too_long", f"問題和選項（或等級）太長了，加起來最多 {LIMIT} 字。")
    if mock:
        return {"answer": example, "confidence": 0.9}

    def read_response(response) -> dict:
        answer, confidence = read(find_answer(response, asked["type"]), names)
        return {"answer": answer, "confidence": confidence}

    return await ai.ask_router(request, IN_PROGRESS, env_file, "/decisions", read_response, json={
        "model": ai.MODEL, "state": text, "questions": {KEY: {**asked, "instructions": question}}})


def read_names(names, word: str, code: str, most: int) -> list[str]:
    """網頁送來的選項或等級。"""
    if names is None:
        names = []
    if not isinstance(names, list) or not all(isinstance(name, str) for name in names):
        raise AiError("bad_request")
    different = {name.strip() for name in names}
    if len(names) < 2:
        raise AiError(code, f"{word}不夠，至少要有 2 個。")
    if len(names) > most:
        raise AiError(code, f"{word}太多了，最多 {most} 個。")
    if "" in different:
        raise AiError(code, f"{word}不可以是空白。")
    if len(different) < len(names):
        raise AiError(code, f"{word}不可以重複。")
    return names


# --- 檢查回覆。不對時都算失敗，不猜。


def find_answer(response, kind: str) -> dict:
    """模型不肯回答時，type 是 refusal。"""
    try:
        answer = response.json()["answers"][KEY]
        if answer["type"] == kind:
            return answer
    except (ValueError, LookupError, TypeError, RecursionError):
        pass
    raise AiError("failed")


def read_yes_no(answer: dict, _names: list[str]) -> tuple[bool, float]:
    p = number(answer.get("noul"), 1)   # 「是」的機率
    return p >= 0.5, abs(2 * p - 1)


def read_choice(answer: dict, names: list[str]) -> tuple[str, float]:
    choice = answer.get("choice")
    if choice not in names:
        raise AiError("failed")
    return choice, read_confidence(answer, choice)


def read_score(answer: dict, names: list[str]) -> tuple[str, float]:
    """score 是 0 到最高等級的小數，0 是第一個等級。剛好在中間時，用比較高的等級。"""
    level = math.floor(number(answer.get("score"), len(names) - 1) + 0.5)
    return names[level], read_confidence(answer, str(level))


def read_confidence(answer: dict, chosen: str) -> float:
    """chosen：答案在 probabilities 裡的名字。"""
    confidence = answer.get("confidence")
    if confidence is None:
        probabilities = answer.get("probabilities")
        if probabilities is None:
            return 0
        if not isinstance(probabilities, dict):
            raise AiError("failed")
        confidence = probabilities.get(chosen, 0)
    return number(confidence, 1)


def number(value, most: int) -> float:
    """0 到 most 的數字。NaN 和 Infinity 也過不了這個比較。"""
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not -ROUNDING <= value <= most + ROUNDING:
        raise AiError("failed")
    return min(max(value, 0), most)
