"""What the platform said when something went wrong, without secrets (docs/design/make-agent.md, section 8.1).

details() makes the 詳細內容 that the student can open. mitac.py is the only caller, so no other code sees the raw
text of the platform. Only the right side of VCStage may show the 詳細內容: not the stage, not another computer.
"""

from __future__ import annotations

import json
import re

HIDDEN = "（已隱藏）"
NOT_JSON = "不是 JSON"
LONGEST = 500       # characters of the platform text on the screen
READ_AT_MOST = 20000
SHORTEST_SECRET = 6   # a shorter one is also a part of normal words

# The step in which the platform failed. The student sees this text.
CHECK_SPACE, MAKE_AGENT, MAKE_APP, ATTACH = "檢查 Space", "建立 agent", "準備聊天", "接上聊天"
READ_TOOLS, ADD_TOOLS, READ_BACK = "讀工具清單", "接上工具", "讀回來核對"
READ_PROVIDERS = "讀 provider"
UPDATE_AGENT, CHAT = "更新 agent", "聊天"
CHECK_USE, DELETE_AGENT, CHECK_AGENT = "檢查誰在用它", "刪除 agent", "檢查 agent"

_URL = re.compile(r"(https?://)(?:[^\s/@\"'<>]*@)?([^\s?#\"'<>]*)(?:[?#][^\s\"'<>]*)?", re.I)
_QUOTED = r"""\\+"[^"]*"|\\*"(?:\\.|[^"\\])*"?|\\*'(?:\\.|[^'\\])*'?"""
_NAME = r"[\w-]{0,40}(?:key|token|secret|passwd|authorization|credential|sessionid|\bsid|金鑰|權杖)"
_PASSWORD = r"[\w-]{0,40}(?:password|pwd|密碼)"
_IS = r"""\\*["']?(?:\s+\w{1,20}){0,2}\s*(?:[:=：]|\bis\b|為|是)\s*"""
_SECRETS = [
    re.compile(r"\b(?:Bearer|Basic)\s+[^\s\"',;]+", re.I),
    re.compile(r"\beyJ[\w-]{5,}(?:\.[\w-]*){0,4}"),                       # a JWT
    # keys of the usual services: models, clouds, git, chat. A short front is also a part of normal words
    re.compile(r"\b(?:sk-|[spr]k_(?:live|test)_|AIza|gh[pousr]_|github_pat_|glpat-|xox[a-z]-|xapp-|ya29\.)[\w-]{6,}"),
    re.compile(r"\b(?:(?:hf|gsk|npm|r8|ntn|dop_v1|lin_api)_|(?:xai|pplx|nvapi|tvly|pypi)-)(?=[a-z_-]*[0-9A-Z])[\w-]{16,}"),
    re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{12,}"),
    re.compile(r"[^\s\"'<>@:,;=()]{1,64}(?:@|%40)[\w-]+(?:\.[\w-]+)+"),   # an Email
]
_NAMED = [
    re.compile(rf"""(\b(?:set-)?cookies?\\*["']?\s*[:=：]\s*)(?:{_QUOTED}|[^\n]+)""", re.I),   # the names in it are also private
    re.compile(rf"({_PASSWORD}{_IS})(?:{_QUOTED}|[^\n]+)", re.I),         # a password can have spaces
    re.compile(rf"({_NAME}{_IS})(?:{_QUOTED}|[^\s,;&}}\]]+)", re.I),
    re.compile(rf"((?:{_NAME}|{_PASSWORD})\s+)(?:{_QUOTED}|(?=\S*\d)\S{{6,}})", re.I),   # token abc123
]
_UUID = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", re.I)
_LONG = re.compile(r"[A-Za-z0-9+_=-]{20,}")
_WITH_SLASH = re.compile(r"(?<![\w/.:+=-])[A-Za-z0-9+/]{38,}={0,2}(?![\w/.+=-])")   # base64. An address has other signs too
_PIECE = re.compile(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+|\d+")   # a word, a short name in capitals or a number


def details(step: str, status: int | None, body: bytes | None = None, error_type: str | None = None,
            secrets: tuple[str | None, ...] = ()) -> dict:
    """{"step", "status", "error_type", "platform_says"}. status is None when no answer came.

    body: the answer of the platform. secrets: the Email and the token of the login."""
    answer = read_answer(body) if body else None
    error_type = error_type or error_type_of(answer)
    says = NOT_JSON if body and body.strip() and answer is None else platform_says(answer)
    return {"step": step, "status": status, "error_type": error_type and hide(error_type, secrets),
            "platform_says": hide(says, secrets)}


def read_answer(body: bytes):
    """The JSON of an answer, or None. When a chat fails at once, the JSON is in an SSE line (Ch.14)."""
    text = body.decode("utf-8", "replace").strip()
    line = next((line for line in text.splitlines() if line.startswith("data:")), None)
    for candidate in (text, line and line[len("data:"):]):
        try:
            return json.loads(candidate) if candidate else None
        except (ValueError, RecursionError):
            pass
    return None


def error_type_of(answer) -> str | None:
    found = answer.get("error_type") if isinstance(answer, dict) else None
    return str(found) if found else None


def platform_says(answer) -> str:
    """Only detail, error and agent_id. The rest can hold what VCStage sent."""
    if not isinstance(answer, dict):
        return ""
    parts = [field_text(answer[field]) for field in ("detail", "error") if answer.get(field)]
    if answer.get("agent_id") is not None:
        parts.append(f"agent_id: {answer['agent_id']}")
    return "\n".join(parts)


def field_text(value) -> str:
    if isinstance(value, list):   # 422: one item for each wrong field. input is what VCStage sent
        return "\n".join(filter(None, map(item_text, value)))
    return value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)


def item_text(item) -> str:
    if not isinstance(item, dict):
        return str(item)
    place = item.get("loc")
    place = ".".join(map(str, place)) if isinstance(place, list) else str(place or "")
    kind = f"（{item['type']}）" if item.get("type") else ""
    return f"{place}：{item.get('msg') or ''}{kind}"


def is_random(text: str, longest_piece: float) -> bool:
    """Long, and made of very short pieces: aB3xQz9K. The words and the numbers in a name for people are longer."""
    letters = re.sub(r"[^A-Za-z0-9]", "", text)
    pieces = _PIECE.findall(text)
    return len(letters) >= 20 and any(map(str.isdigit, letters)) and any(map(str.isalpha, letters)) \
        and len(letters) / len(pieces) < longest_piece


def hide_random(found: re.Match) -> str:
    """A key with no known front. - and _ can be in it, but they also join the parts of a normal name."""
    token = _UUID.sub("", found[0])
    is_mixed = re.search("[a-z]", token) and re.search("[A-Z]", token)
    is_key = any(is_random(part, 3.2 if len(part) < 28 else 4.2) for part in re.split(r"[^A-Za-z0-9]+", token)) \
        or is_mixed and is_random(token, 2.5)
    return HIDDEN if is_key else found[0]


def hide(text: str, secrets: tuple[str | None, ...] = ()) -> str:
    """The text without Emails, passwords, tokens and keys, at most LONGEST characters."""
    if len(text) > READ_AT_MOST:   # and not the last word: it can be half a secret, which no rule finds
        text = re.sub(r"\S+\Z", "", text[:READ_AT_MOST])
    for secret in secrets:
        if secret and len(secret) >= SHORTEST_SECRET:
            text = re.sub(re.escape(secret), HIDDEN, text, flags=re.I)
    text = _URL.sub(r"\1\2", text)
    for pattern in _SECRETS:
        text = pattern.sub(HIDDEN, text)
    for pattern in _NAMED:
        text = pattern.sub(rf"\1{HIDDEN}", text)
    for pattern in (_WITH_SLASH, _LONG):
        text = pattern.sub(hide_random, text)
    return text if len(text) <= LONGEST else text[:LONGEST - 1] + "…"
