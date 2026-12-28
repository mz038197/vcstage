"""When a message of the chat on the right fails: does it go back into the message box, what does the student read about the
圖片, and how does the Session go on?

Agent Builder keeps a refused message in the Session, and the model gets its 圖片 again with each later message, so each one fails.
VCStage finds the invocation id of the refused message, and the next message takes it out (the rewind). The rewind takes out all
that comes after it too. So VCStage uses the id only while that message is the newest one of the student in the Session, and it
never guesses an id. The ids are only in the memory. PEAS keeps no refused message, so there only the texts count.

A message with no 圖片, in a Session with no refused message, makes no more calls to the platform than before.
A 網頁提問 uses only does_work() and can_be_the_images(): its Session goes away, so nothing must be taken out (docs/adr/0022).
This module knows nothing about HTTP.
"""

from __future__ import annotations

import threading
from dataclasses import dataclass
from typing import Sequence

from . import chat_images
from .mitac import (IMAGE_TIMEOUT, REPLY_FAILED, REWIND_NOT_FOUND, AuthError, ForbiddenError, MitacError, NetworkError,
                    NotFoundError, image_names, message_parts, without_images)

Key = tuple   # (Space, App, the id of the Session)

OLD_IMAGES_TOO = "對話裡舊的圖片也會一起送出，所以也可以按「新對話」再試。"
OLD_IMAGES_REFUSED = "agent 沒有回答。對話裡舊的圖片也會一起送出，這個模型可能看不懂圖片。請換一個模型，或按「新對話」。"
NEW_CHAT = "這個對話可能接不下去了。請按「新對話」，再送一次。"
IF_IT_FAILS_AGAIN = "還是不行時，請按「新對話」再試。"
GOES_AWAY = "上面這則訊息沒有送成功。你送出下一則時，它會從對話裡拿掉。"   # below the messages of an opened Session

# A message is the newest one of the student, is not there, has others after it, or has an answer after all
HERE, GONE, LATER, ANSWERED = "here", "gone", "later", "answered"


@dataclass(eq=False)
class Refused:
    """A message that the next one must take out."""
    id: str                       # its invocation id
    after_stop: bool              # it had the note after 停止. The note goes away with it, so the next message needs one
    images: list[str]             # their names on the platform. After the rewind, only VCStage knows them
    is_used: bool = False         # a message with this rewind is on its way
    hides_another: bool = False   # that one was refused too, and nobody could look for it


@dataclass
class Failure:
    """What the browser gets. text: None for the usual text of the error. more: a sentence after the usual text.
    goes_back: the text and the 圖片 go back into the message box. None: a message with no 圖片, as before.
    refused_gone: the refused message before this one is not in the Session any more.
    not_kept: the message stays on the screen, but the Session does not have it, so its 圖片 are no old ones."""
    text: str | None = None
    more: str = ""
    goes_back: bool | None = None
    refused_gone: bool = False
    not_kept: bool = False


class RefusedMessages:
    """What VCStage remembers. A key with None: a refused message can be in the Session, and nobody can take it out."""

    def __init__(self):
        self.lock = threading.Lock()
        self.known: dict[Key, Refused | None] = {}
        self.left_images: dict[Key, list[str]] = {}   # images of refused messages that can still be there, but possibly not in the events
        self.unseen_images: set[Key] = set()   # the connection broke, so the Session can have 圖片 that the screen does not show

    def forget(self, key: Key) -> None:
        """The Session is deleted."""
        with self.lock:
            self.known.pop(key, None)
            self.left_images.pop(key, None)
            self.unseen_images.discard(key)

    def images_of(self, key: Key) -> list[str]:
        """The names of the 圖片 that a delete of the Session possibly does not find in its events."""
        with self.lock:
            refused = self.known.get(key)   # after 停止, nobody knows if the platform did the rewind
            return [*self.left_images.get(key, []), *(refused.images if refused else [])]

    def delete_later(self, client, key: Key, images: list[str]) -> None:
        """The rewind worked. An image that stays gets its next try when the student deletes the Session."""
        def gone(name: str) -> None:
            with self.lock:
                if name in self.left_images.get(key, []):
                    self.left_images[key].remove(name)
        with self.lock:
            self.left_images.setdefault(key, []).extend(images)
        client.delete_images_later(*key, images, gone)

    def waits(self, key: Key) -> bool:
        """Is there a message that the next one takes out?"""
        with self.lock:
            return self.known.get(key) is not None

    def notice(self, key: Key, events: list) -> str | None:
        """What an opened Session says below its messages. events: what the platform has now."""
        with self.lock:
            refused = self.known.get(key)
        return GOES_AWAY if refused and place_of(events, refused.id) == HERE else None


NOTHING = object()   # no key in RefusedMessages.known


class Sending:
    """One message, from before its call to its end: start(), then saw() for each item, then done() or failed(), and in each
    case end()."""

    def __init__(self, messages: RefusedMessages, source, client, key: Key, text: str, images: Sequence[chat_images.Image],
                 after_stop: bool, old_images: bool):
        """source: a chat_source.ChatSource. old_images: the chat has 圖片 in earlier messages."""
        self._messages, self._source, self._client, self._key = messages, source, client, key
        self._text, self._images, self._after_stop, self._old_images = text, images, after_stop, old_images
        self._refused: Refused | None = None   # this message takes it out
        self._found = NOTHING   # what the memory had when this message last looked. Another tab can change it
        self._answered = self._acted = False   # an item came; one with text or a tool came
        self._nothing_sent = False
        self._refused_gone = False

    def start(self) -> dict:
        """The options for run_sse. It can raise a MitacError: then nothing may be sent."""
        with self._messages.lock:
            self._found = self._messages.known.get(self._key, NOTHING)
            if isinstance(self._found, Refused) and not self._found.is_used:
                self._refused = self._found
                self._refused.is_used = True
        if self._refused:
            try:
                self._look(self._events())
            except MitacError:   # the student can have good messages after it now, and a rewind would take them out too
                self._nothing_sent = True
                raise
        if self._refused:
            self._after_stop = self._refused.after_stop
        return {"after_stop": self._after_stop, **({"images": self._images} if self._images else {}),
                **({"rewind": self._refused.id} if self._refused else {})}

    def saw(self, item: dict) -> None:
        self._answered = True
        self._acted |= does_work(item)

    def done(self) -> None:
        """The reply ended without an error."""
        if self._answered:
            self._worked()
        elif self._refused:   # not one item, so it is not sure that the platform did anything
            try:
                self._look(self._events())
            except MitacError:
                pass   # end() keeps the id

    def failed(self, error: MitacError, used_tool: bool) -> Failure:
        """used_tool: also when the student saw nothing of it."""
        failure = self._failure(error, used_tool)
        failure.refused_gone = self._refused_gone
        failure.not_kept = failure.goes_back is False and not self._source.KEEPS_REFUSED and not error.kept
        return failure

    def _failure(self, error: MitacError, used_tool: bool) -> Failure:
        if self._refused and (self._answered or used_tool):   # the agent works, so the platform did the rewind before
            self._worked()
        acted = self._acted or used_tool
        is_refusal = can_be_the_images(error, self._images, acted)
        goes_back = not acted and not error.kept if self._images else None
        if acted:
            return Failure(goes_back=goes_back)
        if self._source.KEEPS_REFUSED and self._images and isinstance(error, NetworkError) \
                and not error.not_sent and not self._nothing_sent:
            with self._messages.lock:
                self._messages.unseen_images.add(self._key)
        if self._source.KEEPS_REFUSED and may_be_there(error) and self._settle(error):
            if error.maybe_images or error.error_type == REWIND_NOT_FOUND:
                return Failure(self._source.IMAGES_REFUSED + NEW_CHAT if is_refusal else NEW_CHAT, goes_back=True)
            return Failure(more=IF_IT_FAILS_AGAIN, goes_back=True)
        if error.error_type == REWIND_NOT_FOUND:   # the refused message is gone already, and the platform did not take this one
            return Failure(REPLY_FAILED, goes_back=True)
        with self._messages.lock:
            old_images = self._old_images or self._key in self._messages.unseen_images
        if is_refusal:
            return Failure(self._source.IMAGES_REFUSED + (OLD_IMAGES_TOO if old_images else ""), goes_back=goes_back)
        if error.maybe_images and old_images:
            return Failure(OLD_IMAGES_REFUSED)
        return Failure(goes_back=goes_back)

    def end(self) -> None:
        """Also after 停止, and when the browser is gone. When no item came then, nobody knows what the platform did."""
        if self._refused and self._answered:
            self._worked()
        if self._refused:
            with self._messages.lock:
                self._refused.is_used = False

    # ---

    def _settle(self, error: MitacError) -> bool:
        """Look at what the Session has now, and remember what the next message must take out. True: a refused message can be
        there, and nobody can take it out."""
        if self._nothing_sent:
            return True
        if self._found is not NOTHING and not self._refused:   # nobody knows its id, or another tab takes it out now
            return error.of_agent
        needs_id = error.of_agent and bool(self._images)
        if not self._refused and not needs_id:
            return False
        try:
            events = self._events()
        except MitacError:
            if self._refused:
                self._refused.hides_another = needs_id
            else:
                self._remember(None)
            return True
        if self._refused:
            self._look(events)
            if self._refused or self._found is None:
                return True
        if not needs_id:
            return False
        id = self._id_of_this(events)
        if id is None and not error.maybe_images and not any(map(self._is_this, events)):
            return False   # the cause is another one, for example a tool, and the message did not get into the Session
        self._remember(Refused(id, self._after_stop, image_names([newest_message(events)])) if id else None)
        return id is None

    def _is_this(self, event) -> bool:
        """Is it the message that VCStage sent?"""
        others, images, _ = without_images(parts_of(event)) if is_of_student(event) else ([], [], [])
        texts = [part["text"].strip() for part in others if isinstance(part, dict) and isinstance(part.get("text"), str)]
        return texts == [message_parts(self._text, self._after_stop)[0]["text"].strip()] \
            and images == [image.for_json() for image in self._images]

    def _id_of_this(self, events: list) -> str | None:
        """Only when it is the newest message of the student, and has no answer. An older one can look the same."""
        newest = newest_message(events)
        id = newest.get("invocationId") if newest and self._is_this(newest) else None
        return id if isinstance(id, str) and id and place_of(events, id) == HERE else None

    def _events(self) -> list:
        return self._client.session_events(*self._key, timeout=IMAGE_TIMEOUT)

    def _look(self, events: list) -> None:
        """Is the refused message still the one to take out? When others came after it, nobody may do it: they would go too."""
        place = place_of(events, self._refused.id)
        if place == GONE:
            self._refused_gone = True
            self._delete_its_images()
        if place == LATER or place == GONE and self._refused.hides_another:
            self._refused = None
            self._remember(None)
        elif place != HERE:
            self._forget()

    def _remember(self, refused: Refused | None) -> None:
        with self._messages.lock:
            other = self._messages.known.get(self._key, NOTHING)
            if other is not self._found:   # also refused in another tab: one id is not enough
                self._messages.left_images.setdefault(self._key, []).extend(
                    name for one in (other, refused) if isinstance(one, Refused) for name in one.images)
                refused = None
            self._messages.known[self._key] = self._found = refused

    def _worked(self) -> None:
        if self._refused:
            self._refused_gone = True
            self._delete_its_images()
        self._forget()

    def _delete_its_images(self) -> None:
        self._messages.delete_later(self._client, self._key, self._refused.images)

    def _forget(self) -> None:
        is_mine = self._refused or self._found is None   # else another tab takes it out now
        self._refused = None
        with self._messages.lock:
            if is_mine and self._messages.known.get(self._key, NOTHING) is self._found:
                self._messages.known.pop(self._key, None)
                self._found = NOTHING


def does_work(item: dict) -> bool:
    """Is this item of the reply more than a thought? After text or a tool, the model has taken the images."""
    return "delta" in item or item.get("activity") == "tool"


def can_be_the_images(error: MitacError, images: Sequence[chat_images.Image], acted: bool) -> bool:
    """Did the model possibly refuse the 圖片 of this message? acted: does_work() was true for an item, or the agent used a tool."""
    return bool(images) and error.maybe_images and not acted


def may_be_there(error: MitacError) -> bool:
    """False: the agent did not get the message, or nobody knows it. Then the id stays, and the next message looks again."""
    if isinstance(error, NotFoundError):
        return error.of_agent or error.error_type == REWIND_NOT_FOUND
    return not isinstance(error, (NetworkError, AuthError, ForbiddenError))


# --- the events of a Session


def parts_of(event) -> list:
    content = event.get("content") if isinstance(event, dict) else None
    parts = content.get("parts") if isinstance(content, dict) else None
    return [part for part in parts if isinstance(part, dict)] if isinstance(parts, list) else []


def is_of_student(event) -> bool:
    """A message. The platform can also write an event of the user with nothing in it."""
    return isinstance(event, dict) and event.get("author") == "user" and any(
        "text" in part or "inlineData" in part for part in parts_of(event))


def newest_message(events: list) -> dict | None:
    return next((event for event in reversed(events) if is_of_student(event)), None)


def place_of(events: list, id: str) -> str:
    at = next((number for number, event in enumerate(events) if is_of_student(event) and event.get("invocationId") == id), None)
    if at is None:
        return GONE
    after = events[at + 1:]
    if any(map(is_of_student, after)):
        return LATER
    has_answer = any(part.get("functionCall") or part.get("text") and not part.get("thought")
                     for event in after for part in parts_of(event))
    return ANSWERED if has_answer else HERE   # answered: it is a message like the others
