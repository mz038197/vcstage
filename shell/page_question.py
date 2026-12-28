"""網頁提問：學生的網頁用 agent.ask 問一個 agent（docs/adr/0008、docs/design/page-question.md）。

這裡只有提問的流程，兩種 agent 來源都用它。HTTP 入口在 server.py，和平台的連線在 mitac.py，和 PEAS 的在 peas_client.py。
"""

from __future__ import annotations

import asyncio
import threading
import time
import uuid
from typing import Awaitable, Callable, Sequence

from . import refused_images
from .chat_images import Image
from .mitac import AuthError, ForbiddenError, MitacError, NetworkError, NotFoundError, TooManyError

PAGE_PREFIX = "page-"   # 臨時 Session 的 ID 開頭。對話清單濾掉這些 Session
SESSION_NAME = "網頁提問"
CONFIRMATION_TOOL = "adk_request_confirmation"   # 平台的「需人工確認」：agent 停下來等人回答

# code: (HTTP 狀態, 給學生看的說明)。說明是 None 時，丟出錯誤的地方自己給說明。
ERRORS = {
    "empty_question": (400, "問題是空白的。"),
    "bad_images": (400, None),   # chat_images.BadImages 說原因和下一步
    "busy": (409, "上一個問題還在想，請等一下。"),
    "not_logged_in": (401, "尚未登入，請打開右邊的「連線設定」登入。"),
    "not_linked": (401, None),   # 只有 PEAS：沒有可以用的課堂金鑰
    "source_closed": (409, None),   # 只有 PEAS：現在不能用，例如還沒有安裝
    "no_list": (400, "現在問不到 agent。請看右邊的說明。"),
    "no_name": (400, "這個網頁沒有寫要問誰。請看右邊的說明。"),
    "list_broken": (400, None),
    "no_chat_agent": (400, None),   # 只給「測試連線」：右邊的聊天沒有可以用的 agent
    # 這幾個的說明給沒有名字的 agent。有名字時，page_hint.CannotAsk 寫出網頁要問的名字。原因只在右邊。
    "agent_not_created": (404, "現在問不到 agent。請看右邊的說明。"),
    "agent_not_found": (404, "現在問不到 agent。請看右邊的說明。"),
    "agent_no_access": (403, "現在問不到 agent。請看右邊的說明。"),
    "agent_no_app": (400, "現在問不到 agent。請看右邊的說明。"),
    "too_many": (429, "現在很多人在用，請過一下再試。"),
    "time_limit": (504, "agent 超過 3 分鐘沒有回答完。它可能已經做了一部分，請先看看結果，再決定要不要再問。"),
    "needs_confirmation": (502, "agent 要先得到確認才能繼續，網頁做不到。請換一個 agent，或問老師。"),
    "empty_answer": (502, "agent 沒有回覆文字。"),
    "images_refused": (502, None),   # 模型可能不收圖片。每種 agent 來源有自己的下一步（ChatSource.IMAGES_REFUSED）
    "network": (502, None),
    "agent_error": (502, None),
}


class PageQuestionError(Exception):
    """網頁提問沒有回答。message 是給學生看的中文說明，code 給程式判斷。"""

    def __init__(self, code: str, message: str | None = None):
        self.code = code
        self.status, text = ERRORS[code]
        self.message = message or text
        super().__init__(self.message)


class PageLeft(Exception):
    """使用者離開了網頁，所以沒有人在等回答。"""


IN_PROGRESS = threading.Lock()   # 一次只有一個網頁提問。右邊的聊天不算
TIME_LIMIT = 180.0               # 秒，從收到要求開始算
CHECK_SECONDS = 0.2              # 等待時，多久看一次網頁還在不在、有沒有超過時間


class WaitingPage:
    """等回答的網頁。收到要求時就建立，因為 3 分鐘從這時開始算。"""

    def __init__(self, has_left: Callable[[], Awaitable[bool]], limit: float | None = None):
        """limit：自己的時間上限（秒）。沒有寫時是 TIME_LIMIT。"""
        self._arrived, self._has_left, self._limit = time.monotonic(), has_left, limit

    async def check(self) -> None:
        """超過時間時丟 time_limit，網頁離開時丟 PageLeft。"""
        if time.monotonic() - self._arrived >= (self._limit or TIME_LIMIT):
            raise PageQuestionError("time_limit")
        if await self._has_left():
            raise PageLeft

    async def run(self, fn, *args):
        """在別的 thread 跑 fn，等它的時候也一直 check()。不再等時，fn 自己跑完，結果不用。"""
        task = asyncio.create_task(asyncio.to_thread(fn, *args))
        try:
            while not (await asyncio.wait({task}, timeout=CHECK_SECONDS))[0]:
                await self.check()
            return task.result()
        finally:
            task.cancel()


async def ask(client, space: int | str, app_id: int | str, question: str, page: WaitingPage,
              on_start: Callable[[], None], on_item: Callable[[dict], None] = lambda item: None,
              images: Sequence[Image] = (), images_refused: str = "") -> str:
    """問一次，回傳回答的文字。已經有一個提問時，馬上丟 busy。不會自動重試，因為工具可能會重做。
    佔到「進行中」的位置時呼叫 on_start，所以 busy 時不會呼叫。
    on_item 看每一個回覆項目（mitac.reply_items），在別的 thread 呼叫。
    images：和問題一起送的圖片，已經用 chat_images.check() 看過。
    images_refused：模型可能不收圖片時的說明，有圖片時一定要給。"""
    if not IN_PROGRESS.acquire(blocking=False):
        raise PageQuestionError("busy")
    try:
        on_start()
        running = PageQuestion(client, space, app_id, question, on_item, images, images_refused)
        try:
            while not await asyncio.to_thread(running.finished.wait, CHECK_SECONDS):
                await page.check()
            return running.result()
        finally:
            running.stop()
    finally:
        IN_PROGRESS.release()


class PageQuestion:
    """一次網頁提問，用自己的 Session。它在自己的 thread 裡跑，最後刪掉圖片和 Session。

    stop() 以後不用等它結束。正在建立 Session 時沒辦法中斷，所以建好後才刪掉，而且不送出問題。"""

    def __init__(self, client, space: int | str, app_id: int | str, question: str, on_item: Callable[[dict], None],
                 images: Sequence[Image], images_refused: str):
        self._on_item, self._images, self._images_refused = on_item, images, images_refused
        self._client, self._space, self._app_id, self._question = client, space, app_id, question
        self._session_id: str | None = None
        self._stream = None
        self._sent = False   # 問題可能已經送到平台
        self._stopped = False
        self._answer, self._error = "", None
        self.finished = threading.Event()   # 有結果了。刪除圖片和 Session 在這以後，學生不用等
        threading.Thread(target=self._run, daemon=True).start()

    def result(self) -> str:
        """finished 以後才可以呼叫。"""
        if self._error is not None:
            raise self._error
        return self._answer

    def stop(self) -> None:
        """關掉和平台的連線。已經結束時什麼都不會發生。"""
        self._stopped = True
        if self._stream is not None:
            self._stream.close()

    def _run(self) -> None:
        try:
            self._answer = self._ask_platform()
        except Exception as e:   # 也包括沒想到的錯誤：result() 會在等待的那一邊丟出來
            self._error = e
        finally:
            self.finished.set()
        if self._session_id is not None:
            self._delete_session()

    def _ask_platform(self) -> str:
        try:
            self._session_id = self._client.create_session(
                self._space, self._app_id, SESSION_NAME, session_id=PAGE_PREFIX + uuid.uuid4().hex[:12])
            return "" if self._stopped else self._read_answer()
        except AuthError as e:
            raise PageQuestionError("not_logged_in") from e
        except TooManyError as e:
            wait = f"現在很多人在用，請過 {e.seconds} 秒再試。" if e.seconds else None
            raise PageQuestionError("too_many", wait) from e
        except ForbiddenError as e:
            raise PageQuestionError("agent_no_access") from e
        except NotFoundError as e:   # App 已經被刪掉
            raise PageQuestionError("agent_not_found") from e
        except NetworkError as e:
            raise PageQuestionError("network", self._explain(e)) from e
        except MitacError as e:
            raise PageQuestionError("agent_error", self._explain(e)) from e

    def _read_answer(self) -> str:
        self._stream = stream = self._client.run_sse(self._space, self._app_id, self._session_id, self._question,
                                                     **({"images": self._images} if self._images else {}))
        if self._stopped:   # stop() 剛剛來了，可能還沒看到 stream。還沒有讀，所以連線還沒有開
            stream.close()
        self._sent = True
        texts, acted = [], False
        try:
            for item in stream:
                self._on_item(item)
                acted |= refused_images.does_work(item)
                if item.get("tool") == CONFIRMATION_TOOL:
                    raise PageQuestionError("needs_confirmation")
                texts.append(item.get("delta", ""))   # 動態和 PEAS 的 notice 只給右邊的聊天，網頁沒有地方顯示
        except MitacError as e:   # 和右邊的對話用同一個判斷，而且也比錯誤的種類先看
            if refused_images.can_be_the_images(e, self._images, acted or stream.used_tool()):
                raise PageQuestionError("images_refused", self._explain(e, self._images_refused)) from e
            raise
        finally:
            stream.close()
        answer = "".join(texts)
        if not answer.strip():
            raise PageQuestionError("empty_answer")
        return answer

    def _explain(self, error: MitacError, text: str | None = None) -> str:
        """text：代替錯誤自己的說明。"""
        text = text or str(error)
        return f"{text.removesuffix('。')}。它可能已經做了一部分。" if self._sent and not error.not_begun else text

    def _delete_session(self) -> None:
        try:
            # 先刪圖片：平台刪 Session 時不會刪它們，而且只有 Session 的事件有它們的名字。
            # 圖片可能還在時，留著 Session。下次登入後的清理會再刪一次（page_question_cleanup.py）。
            if self._images and self._sent and not self._client.delete_images(self._space, self._app_id, self._session_id):
                return
            self._client.delete_session(self._space, self._app_id, self._session_id)
        except MitacError:
            pass   # 學生已經拿到回答。只是平台上多了一個臨時 Session，對話清單看不到它
