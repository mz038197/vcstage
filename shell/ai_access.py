"""朗讀、語音輸入、決策、即時字幕、即時通話和即時口譯用哪一把課堂金鑰和哪一個模型（docs/adr/0012 和 0014）。

金鑰：選 PEAS 時先用連結的，沒有或不能用時用 .env 的。選 Agent Builder 時只用 .env 的，以前連結過也一樣。
模型：先送 AUTO。router 只在老師選「學生自選」時拒絕它，這時才問清單，並記住選好的模型 KEEP_SECONDS 秒。
所以「自動」不多問，老師在上課時改設定，下一次呼叫就照新的做。兩種來源的模型規則一樣。
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, TypeVar

import requests

from . import agent_source, ai, router_link
from .ai import AiError, ModelNotAllowed
from .router_models import AUTO, open_models

T = TypeVar("T")
KEEP_SECONDS = 60   # 老師改了模型的順序時，最多晚這麼久才照新的順序
PICKED: dict[str, tuple[str, str, float]] = {}   # 「學生自選」時，清單的路徑: (金鑰, 模型, 什麼時候問的)。只在記憶體


@dataclass(frozen=True)
class OnlyModel:
    """「學生自選」時，這個功能只能用這個模型。why：清單裡沒有它時，給使用者看的原因。"""
    name: str
    why: str

    def pick(self, names: list[str]) -> str:
        if self.name not in names:
            raise AiError("not_open", self.why)
        return self.name


@dataclass(frozen=True)
class FirstOf:
    """「學生自選」時，這個功能用清單裡這個供應商的第一個模型。"""
    provider: str

    def pick(self, names: list[str]) -> str:
        for name in names:
            if name.startswith(f"{self.provider}@"):
                return name
        raise AiError("not_open")


@dataclass(frozen=True)
class Access:
    root: Path       # 專案的資料夾
    env_file: Path

    def ask(self, send: Callable[..., requests.Response], path: str, only: OnlyModel | None, content: dict) -> requests.Response:
        """用對的金鑰和模型，把 content 送到 path。send 是 ai.send，每次呼叫最多讓一個模型開始工作。"""
        kind = "json" if "json" in content else "data"

        def post(key: str, model: str) -> requests.Response:
            return send("POST", key, path, **{**content, kind: {"model": model, **content[kind]}})

        return self.with_key(lambda key: with_model(send, key, f"{path}/models", only, lambda model: post(key, model)))

    def with_key(self, work: Callable[[str], T]) -> T:
        """用對的金鑰做 work(金鑰)。即時字幕、即時通話和即時口譯直接用這個，因為它們不是一次 HTTP 呼叫。
        router 說連結的金鑰不能用時（401），它還沒做任何事，所以可以再用 .env 的做一次。"""
        if agent_source.load(self.root).id != agent_source.PEAS:
            return work(ai.read_key(self.env_file))
        linked = router_link.linked_key(self.root)
        problem = linked.problem
        if linked.key:
            try:
                return work(linked.key)
            except AiError as error:
                if error.code != "key_rejected":
                    raise
            try:
                router_link.key_refused(self.root, linked.key)
            except OSError:   # 寫不了檔案：下一次再發現它不能用
                pass
            problem = router_link.WHY[router_link.EXPIRED]
        try:
            return work(ai.read_key(self.env_file))
        except AiError as error:
            if error.code not in ("key_missing", "key_rejected"):
                raise
            raise AiError(error.code, problem) from None   # 用 PEAS 的學生不必貼金鑰，所以請他連結


def with_model(send, key: str, models: str, only: OnlyModel | FirstOf | None, work: Callable[[str], T]) -> T:
    """用對的模型做 work(模型)。router 不讓這堂課用它時，work 丟 ModelNotAllowed。models：這個功能的模型清單的路徑。"""
    def choose() -> str:
        names = open_models(lambda where: send("GET", key, where), models)
        if AUTO in names:
            PICKED.pop(models, None)
            return AUTO
        if not names:
            raise AiError("not_open")
        model = only.pick(names) if only else names[0]
        PICKED[models] = key, model, time.monotonic()
        return model

    known_key, model, asked_at = PICKED.get(models, (None, AUTO, 0.0))
    if known_key != key:
        model = AUTO
    elif time.monotonic() - asked_at >= KEEP_SECONDS:
        model = choose()
    try:
        return work(model)
    except ModelNotAllowed:   # 老師的設定和我們知道的不同。模型還沒開始工作
        other = choose()
        if other == model:
            raise
        return work(other)
