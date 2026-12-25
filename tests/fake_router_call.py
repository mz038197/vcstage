"""What only 即時通話 has on the WebSocket of the fake router (fake_router_realtime.py): no intent in the address.

The test is OpenAI and says what happens: begins_answer(), places(), speaks(), words(), calls_tool(), ends_answer(),
hears_user(), user_is_ready() and user_words(). An interruption is hears_user() while an answer is open.
As OpenAI, it takes each result of a tool, and it refuses a response.create while an answer is open. The router ends a call with ends(code): ENDS has the codes.

The events have the fields of https://developers.openai.com/api/reference/resources/realtime/server-events (2026-12-26). The codes
and the first settings are from vans_coding_router: voice_conversation_end.py, voice_conversation.py and errors.py in src/domain.
"""

import base64
import json

from fake_router_realtime import Connection

INTENT = ""
ENDS = ("voice_conversation_time_limit", "voice_conversation_idle", "voice_conversation_class_ended",
        "voice_conversation_replaced", "voice_conversation_model_removed", "voice_conversation_key_invalid",
        "voice_conversation_too_slow", "voice_conversation_check_failed")


class CallConnection(Connection):
    session_type = "realtime"
    first_settings = {"instructions": "the default words of OpenAI", "audio": {
        "input": {"transcription": None, "turn_detection": {"type": "server_vad"}}, "output": {"voice": "alloy"}}}

    def __init__(self, http, changed):
        super().__init__(http, changed)
        self.answer = None              # the id of the open answer
        self._answers = 0
        self._slow = False
        self._output: list[dict] = []   # the complete items of the open answer

    # --- what the AI does

    def begins_answer(self, slow=False):
        """slow: the event is still on its way when VCStage asks for an answer."""
        self._answers += 1
        self.answer, self._output, self._slow = f"resp_{self._answers}", [], slow
        if not slow:
            self._tells_of_answer()
        return self.answer

    def _tells_of_answer(self):
        self._slow = False
        self.says("response.created", response={"id": self.answer, "status": "in_progress", "output": []})

    def speaks(self, item, sound, answer=None):
        """Sound of the AI, PCM16. answer: another answer than the open one, for sound that comes late."""
        self._part("response.output_audio.delta", item, answer, delta=base64.b64encode(sound).decode())

    def places(self, item, previous, role="assistant"):
        """The place of an item in the conversation: after the item `previous`, or at the start (None)."""
        self.says("conversation.item.added", previous_item_id=previous,
                  item={"id": item, "type": "message", "status": "in_progress", "role": role, "content": []})

    def words(self, item, text, answer=None):
        """The next words that the AI says."""
        self._part("response.output_audio_transcript.delta", item, answer, delta=text)

    def all_words(self, item, text, answer=None):
        self._part("response.output_audio_transcript.done", item, answer, transcript=text)

    def calls_tool(self, name, arguments, call_id="call_1", item="tool_1"):
        """The AI asks for a tool. The call is also in the end of the answer."""
        call = {"id": item, "type": "function_call", "status": "completed", "name": name, "call_id": call_id,
                "arguments": arguments if isinstance(arguments, str) else json.dumps(arguments)}
        self.says("response.output_item.done", response_id=self.answer, output_index=len(self._output), item=call)
        self._output.append(call)

    def ends_answer(self, status="completed", reason=None):
        details = {"type": status, "reason": reason} if reason else None
        self.says("response.done", response={"id": self.answer, "status": status, "status_details": details,
                                             "output": self._output})
        self.answer = None

    def _part(self, kind, item, answer=None, **fields):
        self.says(kind, response_id=answer or self.answer, item_id=item, output_index=0, content_index=0, **fields)

    # --- what the AI service hears

    def hears_user(self, item="user_1"):
        """The user begins to speak. As interrupt_response says, the open answer is cancelled."""
        self.says("input_audio_buffer.speech_started", audio_start_ms=0, item_id=item)
        if self.answer:
            self.ends_answer("cancelled", "turn_detected")

    def user_is_ready(self, item, previous):
        """The user stopped speaking, so the item has its place now. Its words come later."""
        self.says("input_audio_buffer.committed", item_id=item, previous_item_id=previous)
        self.places(item, previous, "user")

    def user_words(self, item, text, final=True):
        """The words of the user, only when VCStage asked for them. They can come after the answer of the AI."""
        kind, field = ("completed", "transcript") if final else ("delta", "delta")
        self.says(f"conversation.item.input_audio_transcription.{kind}", item_id=item, content_index=0, **{field: text})

    # --- the end, and what the router does by itself

    def ends(self, code, message="router-own-words"):
        self.fails(code, message)

    def take(self, event, realtime):
        super().take(event, realtime)
        if event["type"] == "conversation.item.create" and not self._slow:   # a slow answer comes before all other events
            self.says("conversation.item.added", previous_item_id=None, item={"id": "result", **event["item"]})
        elif event["type"] == "response.create" and self.answer:
            if self._slow:
                self._tells_of_answer()
            self.says("error", error={"type": "invalid_request_error", "code": "conversation_already_has_active_response",
                                      "message": "own words of OpenAI", "event_id": event.get("event_id")})
        elif event["type"] == "conversation.item.truncate":
            self.says("conversation.item.truncated",
                      **{name: event[name] for name in ("item_id", "content_index", "audio_end_ms")})
