"""The chat with the agents of PEAS on this computer (docs/adr/0014): the peas_chat.PeasClient outside the 模擬模式.

The agents run in a program of their own (shell/peas_process.py). It starts with the first message, and again after it ended.
Only a message starts a call of the model, and it uses only the linked key (shell/router_link.py), never the one in .env.
The program keeps what the agent remembers in .vcstage/peas/chats/, and the student reads it from there (shell/peas_sessions.py).
"""

from __future__ import annotations

import queue
import shutil
import threading
import time
import uuid
from contextlib import suppress
from dataclasses import dataclass
from pathlib import Path
from typing import IO, Callable, Iterator, Sequence

from . import (agent_files, ai, my_tools, peas_chat_images, peas_install, peas_model, peas_sessions, peas_tools, peas_vans_mcp,
               platform_errors, router_link)
from .chat_images import Image
from .mitac import (AuthError, MitacError, NetworkError, NotFoundError, ReplyStream, delta_item, message_parts, thinking_item,
                    tool_item)
from .peas import peas_protocol as protocol
from .peas_process import CLOSED, ENDED, GONE, HANGS, NOT_STARTED, OTHER_VERSION, TOO_SLOW, PeasProcess

PROGRAM = Path(__file__).resolve().parent / "peas" / "program.py"   # a test puts another program here
MAX_TOOL_ROUNDS = 10   # for one reply (docs/adr/0014). An estimate, and the only place with the number
MAX_IMAGES = 10        # the newest ones of the Session that each call of the model gets. The only place with the number
WAIT_SECONDS = 0.1     # between two looks at the stopped reply before this one
# Settings of a developer that the packages of PEAS read by themselves. The first two can send each chat to another service
NOT_FOR_PEAS = ("LANGSMITH_", "LANGCHAIN_", "DDGS_PROXY")

PAGE_LIMIT_NOTE = f"（我已經用了 {MAX_TOOL_ROUNDS} 輪工具，所以先停在這裡。）"   # nobody can go on with a Session that is not kept
LIMIT_NOTE = f"（我已經用了 {MAX_TOOL_ROUNDS} 輪工具，所以先停在這裡。要我接著做的話，請說「繼續」。）"
NO_CHAT = "找不到這個對話。請按「新對話」再試一次。"
CHAT_ELSEWHERE = "另一個 VCStage 視窗正在用這個對話，所以沒有刪除。請等它回答完，再試一次。"
AGENT_ELSEWHERE = "這個 agent 正在另一個 VCStage 視窗回答，所以什麼都沒有刪。請等它回答完，再試一次。"
AGAIN = "再試一次，就會重新啟動它。"
WHY_GONE = {
    ENDED: "PEAS 的程式自己結束了{code}，所以沒有回答完。" + AGAIN,
    NOT_STARTED: "PEAS 的程式啟動不了{code}。請更新 VCStage，再試一次。還是不行就問老師。",
    TOO_SLOW: "等了很久，PEAS 的程式還沒有啟動好。請先關掉不用的程式。" + AGAIN,
    OTHER_VERSION: "VCStage 更新過了，和正在執行的不一樣。請關掉 VCStage，再執行 uv run app。",
    HANGS: "PEAS 的程式沒有反應，所以 VCStage 關掉了它。" + AGAIN,
    CLOSED: "VCStage 正在關閉，所以沒有回答完。",
}
CLASS_NOT_STARTED = "課堂還沒開始，所以 agent 還不能回答。請等上課後再試。"
TOO_MANY = "現在很多人在用，agent 還不能回答。請過一下再試。"
TOO_LONG = "內容太長了，agent 讀不完。請縮短，或分成幾次。"
MODEL_FAILED = "模型沒有給出可以用的回答。請過一下再試，還是不行就問老師。"
REFUSED_BY_CODE = {"api_key_not_started": CLASS_NOT_STARTED, "model_not_allowed": peas_model.NO_MODEL, "upstream_busy": TOO_MANY,
                   "context_length_exceeded": TOO_LONG}
REFUSED_BY_STATUS = {403: "router 不讓 agent 用模型。請告訴老師。", 413: TOO_LONG, 429: TOO_MANY, 503: TOO_MANY}
FAILED = {   # category: (the class of the error, the text)
    protocol.NETWORK: (NetworkError, "連不到 router，或連線斷了，所以沒有回答完。請檢查網路，再試一次。"),
    protocol.TIMEOUT: (MitacError, "等太久了，模型還沒有回答。請過一下再試。"),
    protocol.TOO_LONG: (MitacError, TOO_LONG),
    protocol.NOT_SAVED: (MitacError, "讀不了或寫不了這個對話的檔案，所以 agent 不會記得這則訊息。"
                                     "請關掉正在使用 .vcstage 資料夾的程式，再試一次。"),
    protocol.FAILED: (MitacError, "agent 沒有回答完。請再試一次，還是不行就按「新對話」。"),
}
PAGE_FAILED = "agent 沒有回答完。請再試一次，還是不行就問老師。"   # a page has no 「新對話」


@dataclass
class Chat:
    """A Session that somebody used since the start of VCStage. All the others are only in their files."""
    id: str
    ids: tuple
    file: Path | None   # None: it is not kept and not listed
    images_of: Path   # its images are next to this file (shell/peas_chat_images.py). Without a chat file, they go away with the reply
    writer: Run | None = None   # the program has this reply. After 停止 it can still run. Only one: it writes the file
    deleted: bool = False


class RealPeas:
    def __init__(self, root: Callable[[], Path], my_tools_port: peas_tools.MyToolsPort = lambda: (None, "")):
        """root: the project folder. my_tools_port: the open tool port. Both are asked again for each message."""
        self._root, self.my_tools_port = root, my_tools_port
        self._lock = threading.Lock()   # for the chats and for the program
        self._chats: dict[str, Chat] = {}
        self._locks: dict[Path, IO] = {}   # the locks of the chat files that a reply of this VCStage can write
        self._program: PeasProcess | None = None
        self._old: list[PeasProcess] = []   # retired. A reply can still run in them
        self._closed = False

    # --- peas_chat.PeasClient

    def list_sessions(self, place, file) -> list[dict]:
        with self._lock:
            return peas_sessions.listed(chats_folder(self._root(), file))

    def session_history(self, place, file, session_id: str) -> list[dict]:
        with self._lock:
            chat = self._chat(place, file, session_id)
        return peas_sessions.messages(chat.file) if chat.file else []

    def create_session(self, place, file, name: str, session_id: str | None = None) -> str:
        """session_id: for one question that leaves nothing behind. This Session is only in the memory, until delete_session."""
        root = self._root()
        linked(root)
        if session_id:
            with self._lock:
                self._chats[session_id] = Chat(session_id, (place, file), None, peas_chat_images.of_page(root, file, session_id))
            return session_id
        id = uuid.uuid4().hex
        try:
            peas_sessions.create(chats_folder(root, file) / f"{id}.jsonl", name)
        except OSError as error:
            raise MitacError(peas_sessions.IN_USE) from error
        return id

    def delete_images(self, place, file, session_id: str) -> bool:
        return True   # delete_session does it

    def delete_session(self, place, file, session_id: str) -> None:
        with self._lock:
            chat = self._chat(place, file, session_id)
            try:
                self._remove(chat)
            except peas_sessions.InUse as error:
                raise MitacError(CHAT_ELSEWHERE) from error
            except OSError as error:
                raise MitacError("刪不掉這個對話的檔案。請關掉正在使用 .vcstage 資料夾的程式，再試一次。") from error
            chat.deleted = True
            del self._chats[chat.id]

    def delete_chats(self, place, file) -> None:
        folder = chats_folder(self._root(), file)
        gone = folder.with_name(f"-{uuid.uuid4().hex[:8]}")   # no Agent 設定 can have this name. Short: Windows limits a path
        with self._lock:
            self._put_away(folder, gone)
            for chat in [chat for chat in self._chats.values() if chat.ids == (place, file)]:
                chat.deleted = True
                del self._chats[chat.id]
                with suppress(MitacError, OSError):
                    self._remove(chat)
        shutil.rmtree(gone, ignore_errors=True)

    def _put_away(self, folder: Path, gone: Path) -> None:
        """No other VCStage writes one of the chats, or an InUse. The replies of this one end by themselves: release()."""
        held: dict[Path, IO] = {}
        try:
            with peas_sessions.door(folder):
                try:
                    for file in peas_sessions.files_in(folder):
                        if file not in self._locks:
                            held[file] = peas_sessions.lock(file)
                    folder.rename(gone)   # the whole folder at once: when one file is in use, all stay
                except FileNotFoundError:
                    pass   # nobody chatted with it yet
                finally:
                    for file, lock in held.items():
                        peas_sessions.free(file, lock)
        except peas_sessions.InUse as error:
            raise peas_sessions.InUse(AGENT_ELSEWHERE) from error

    def run_sse(self, place, file, session_id: str, text: str, after_stop: bool = False,
                images: Sequence[Image] = ()) -> ReplyStream:
        root = self._root()
        with self._lock:
            chat = self._chat(place, file, session_id)
        key = linked(root)
        run = Run(self, root, chat, message_parts(text, after_stop)[0]["text"], key, instructions(root, file), images)
        return ReplyStream(run.items(), run.stop)

    def close(self) -> None:
        """VCStage closes: no program stays."""
        with self._lock:
            self._closed, programs = True, [*self._old, *([self._program] if self._program else [])]
        for program in programs:
            program.stop()

    # ---

    def _chat(self, place, file, session_id: str) -> Chat:
        chat = self._chats.get(session_id)
        if chat and chat.file is None and chat.ids == (place, file):
            return chat
        path = peas_sessions.chat_file(chats_folder(self._root(), file), session_id)
        if path is None:   # also after another program deleted it
            raise NotFoundError(NO_CHAT)
        return self._chats.setdefault(session_id, Chat(session_id, (place, file), path, path))

    def program(self, root: Path, reply: str) -> PeasProcess:
        """The program that runs, or a new one. After an update of the packages it is another one, and also after a stopped
        reply that did not end. It keeps a place for the reply with this id: start the reply, or free the place."""
        python, why = peas_install.python(root)
        if python is None:
            raise MitacError(why)
        command = [str(python), "-I", "-X", "utf8", str(PROGRAM)]   # -I: no setting and no folder of this computer changes it
        with self._lock:
            old = self._program
            if self._closed:
                raise MitacError(WHY_GONE[CLOSED])
            if old and old.command == command and old.take_place(reply):
                return old
            env = {name: value for name, value in my_tools.environment(root).items() if not name.upper().startswith(NOT_FOR_PEAS)}
            try:
                self._program = PeasProcess(command, root, env)
            except OSError as error:
                raise MitacError(WHY_GONE[NOT_STARTED].format(code=f"（{type(error).__name__}）")) from error
            new = self._program
            new.take_place(reply)   # when it ended already, the reply says why
            self._old = [one for one in [*self._old, old] if one and one.works]
        if old:
            old.retire()
        return new

    def _remove(self, chat: Chat) -> None:
        """A reply that still runs writes the file at its end. Until then the Session is only hidden, and release() removes it."""
        if chat.file is None:
            return
        if chat.writer:
            peas_sessions.hide(chat.file)
            return
        lock = peas_sessions.lock(chat.file)
        try:
            peas_sessions.remove(chat.file)
        finally:
            peas_sessions.free(chat.file, lock)

    def claim(self, chat: Chat, run: Run) -> bool:
        """Two replies must not write one chat file. False: another one still runs. An InUse: one of another VCStage runs."""
        with self._lock:
            if chat.deleted:
                raise NotFoundError(NO_CHAT)
            if chat.writer:
                return False
            if chat.file:
                with peas_sessions.door(chat.file.parent):
                    lock = peas_sessions.lock(chat.file)
                if peas_sessions.chat_file(chat.file.parent, chat.id) is None:   # another VCStage deleted it a moment ago
                    peas_sessions.free(chat.file, lock)
                    raise NotFoundError(NO_CHAT)
                self._locks[chat.file] = lock
            chat.writer = run
            return True

    def release(self, chat: Chat) -> None:
        """The reply that had the chat ended, or it did not start."""
        with self._lock:
            chat.writer = None
            if chat.file is None:
                with suppress(OSError):   # another program holds one. The next start of VCStage tries again
                    peas_chat_images.remove(chat.images_of)
                return
            if chat.deleted:
                with suppress(OSError):   # it is hidden, and list_sessions tries again
                    peas_sessions.remove(chat.file)
            else:
                with suppress(MitacError, OSError):
                    peas_sessions.remove_unused_images(chat.file)
            peas_sessions.free(chat.file, self._locks.pop(chat.file))


class Run:
    """One reply, from the message of the student to its end. The program can need longer than the screen: after 停止, the
    stream ends at once, and hear() still gets the end."""

    def __init__(self, client: RealPeas, root: Path, chat: Chat, sent_text: str, key: str, instructions: str,
                 images: Sequence[Image]):
        self._client, self._root, self._chat, self._key = client, root, chat, key
        self._sent_text, self._instructions, self._images = sent_text, instructions, images
        self._id = uuid.uuid4().hex
        self._paths: list[str] = []   # the files of the images, as the chat file has them
        self._lock = threading.Lock()
        self._model, self._is_choice = "", False   # its id at the router, and if the student chose it
        self._program: PeasProcess | None = None   # it has the message
        self._stopped = False
        self._items: queue.SimpleQueue[dict | MitacError | None] = queue.SimpleQueue()   # None: the end
        self._said = ""
        self._activity: dict | None = None   # the last one, until text comes
        self._used_tool = False   # since the last text
        self._links: set[str] = set()   # the notices with a link that the student has

    def items(self) -> Iterator[dict]:
        """The items of the stream. Nothing happens before the first read, so a 停止 before it sends nothing."""
        while not self._client.claim(self._chat, self):
            time.sleep(WAIT_SECONDS)
            if self._stopped:
                return
        program, sent = None, False
        try:
            if self._chat.file:
                peas_sessions.read_rows(self._chat.file)   # a broken file must not get to the program: it would lose a part of it
            if not self._ask_model():
                return
            program = self._client.program(self._root, self._id)
            with self._lock:
                if self._stopped:
                    return
                self._program = program
            program.reply(self._start(), self.hear)
            sent = True   # from here on, hear() gets the end
            if self._stopped:   # 停止 came between these lines, when the program did not know the reply yet
                program.stop_reply(self._id)
        except MitacError as error:
            error.not_begun = not sent
            raise
        finally:
            if not sent:
                if program:
                    program.free_place(self._id)
                self._client.release(self._chat)
        while (item := self._items.get()) is not None:
            if isinstance(item, MitacError):
                raise item
            yield item

    def _ask_model(self) -> bool:
        """Ask the router which model it is now. False: 停止 came first."""
        call = ai.RouterCall(lambda send: peas_model.for_message(self._root, self._chat.ids[1], self._key, send))
        try:
            while not call.finished.wait(WAIT_SECONDS):
                if self._stopped:
                    return False
            self._model, self._is_choice = call.result()
        finally:
            call.close()
        return True

    def stop(self) -> None:
        with self._lock:
            self._stopped, program = True, self._program
        self._items.put(None)
        if program:
            program.stop_reply(self._id)

    def _start(self) -> dict:
        python = Path(self._program.command[0])
        file = self._chat.ids[1]
        # 這台電腦 is only for the chat, which is kept. Another Session can be a 網頁提問, and its text can come from other people
        given = peas_tools.servers(self._root, file, self._client.my_tools_port, self._key, this_computer=self._chat.file is not None)
        for notice in given.notices:
            self._items.put(notice_item(notice))
        if given.asks:
            self._items.put({**notice_item(peas_tools.NOT_AGREED), "agent_window": file})
        try:   # the last step before the program gets the message. release() removes them when it does not get into the chat
            images = peas_chat_images.save(self._chat.images_of, self._images)
        except OSError as error:
            raise MitacError(peas_sessions.IN_USE) from error
        self._paths = images
        return {"id": self._id, "chat_file": self._chat.file and str(self._chat.file), "project": str(self._root),
                "workspace": str(python.parent.parent / "workspace"),   # new packages get a new environment, so a new one too
                "instructions": "\n\n".join([self._instructions, *given.about]), "message": self._sent_text,
                "images": images, "max_images": MAX_IMAGES, "max_tool_rounds": MAX_TOOL_ROUNDS,
                "model": {"url": ai.ROUTER, "name": self._model, "key": self._key},
                "mcp_servers": given.servers, "builtin_tools": given.builtin_tools,
                "file_limit": given.file_limit}

    # --- from the program, on its thread

    def hear(self, message: dict) -> None:
        kind = message["kind"]
        if kind == "no_server":
            self._items.put(notice_item(peas_tools.no_server(message["server"], message["why"])))
        elif kind == "no_tools":
            self._items.put(notice_item(peas_tools.no_tools(message["server"], message["tools"])))
        elif kind == "connect":
            text = peas_vans_mcp.why_link(message["url"], peas_tools.VANS_MCP_URL)
            if text and text not in self._links:   # one time for one answer
                self._links.add(text)
                self._items.put(notice_item(text, message["url"]))
        elif kind == "text":
            self._say(message["text"])
        elif kind == "thinking":
            self._show(thinking_item())
        elif kind == "tool":
            self._used_tool = True
            self._show(tool_item(message["tool"], message["tool_name"]) if message["phase"] == "start" else thinking_item())
        elif kind == "end":
            self._end(message["reason"])
        else:
            error = why_gone(message) if kind == GONE else self._why_failed(message)
            self._finish(error)

    def _say(self, text: str) -> None:
        if self._used_tool and self._said:   # what it says after a tool is a new paragraph
            text = "\n\n" + text
        self._used_tool, self._activity = False, None
        self._said += text
        self._items.put(delta_item(text))

    def _show(self, activity: dict) -> None:
        if activity != self._activity:
            self._activity = activity
            self._items.put(activity)

    def _end(self, reason: str) -> None:
        if reason == protocol.ROUND_LIMIT:
            self._used_tool = True
            self._say(LIMIT_NOTE if self._chat.file else PAGE_LIMIT_NOTE)
            with suppress(MitacError, OSError):   # it is only missing when the student opens this Session again
                if self._chat.file:
                    peas_sessions.add_note(self._chat.file, LIMIT_NOTE)
        self._finish(None)

    def _finish(self, last: MitacError | None) -> None:
        self._client.release(self._chat)
        if last and self._chat.file and self._paths:   # the program can also fail after it wrote the chat
            last.kept = peas_sessions.has_images(self._chat.file, self._paths)
        self._items.put(last)

    def _why_failed(self, message: dict) -> MitacError:
        category, status, code = message["category"], message["status"], message["code"]
        details = platform_errors.details(platform_errors.CHAT, status, error_type=code or message["error_type"])
        if category != protocol.REFUSED:
            of, text = FAILED[category]
            if category == protocol.FAILED and self._chat.file is None:
                text = PAGE_FAILED
            return of(text, details=details)
        if status == 401:   # only the key: the router gives another status for its own provider
            return AuthError(peas_model.key_refused(self._root, self._key), status, code, details)
        if code == "model_not_allowed" and self._is_choice:   # the teacher closed it in this moment
            return MitacError(peas_model.NOT_OPEN, status, code, details)
        known = REFUSED_BY_CODE.get(code) or REFUSED_BY_STATUS.get(status)
        error = MitacError(known or MODEL_FAILED, status, code, details)
        error.maybe_images = not known and status is not None and 400 <= status < 500   # 5xx: the model did not work at all
        return error


def chats_folder(root: Path, file: str) -> Path:
    """The chats of one agent. file: the name of its Agent 設定."""
    return peas_install.folder(root) / "chats" / file


def notice_item(text: str, link: str | None = None) -> dict:
    """The student must know it, and the reply goes on. It is only on the screen: neither the chat nor the agent keeps it.
    link: an address that the student can open. With agent_window, the file of an agent, dock.js shows a button that opens its window."""
    return {"notice": text, "link": link} if link else {"notice": text}


def linked(root: Path) -> str:
    """The linked key, or an AuthError that sends the student to step 3."""
    found = router_link.linked_key(root)
    if found.key is None:
        raise AuthError(found.problem)
    return found.key


def instructions(root: Path, file: str) -> str:
    """Who the agent is, from its Agent 設定 of this moment."""
    found = agent_files.read_all(root).get(file)
    if found is None:
        raise NotFoundError("這個 agent 不在了。")
    if found.settings is None:
        raise MitacError(f"這個 agent 現在不能聊天。{file}.md：{found.problem}")
    return f"你的名字：{found.settings.name}\n你的用途：{found.settings.purpose}\n\n{found.settings.personality}"


def why_gone(message: dict) -> MitacError:
    code = message["code"]
    error = MitacError(WHY_GONE[message["why"]].format(code="" if code is None else f"（代碼 {code}）"))
    error.not_begun = message["why"] in (NOT_STARTED, TOO_SLOW, OTHER_VERSION)
    return error
