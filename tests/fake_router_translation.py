"""What only 即時口譯 has on the WebSocket of the fake router (fake_router_realtime.py): GET /v1/realtime/translations.

As in vans_coding_router (origin/master 0adf365), the router first sends a session.update of its own to OpenAI: English, and no
original words (opening_session_update in src/domain/realtime_translation.py). It relays each answer. It takes only three
events of a program, and refuses each other one without an end (src/domain/realtime_translation_settings.py). After
session.close, OpenAI sends the last part and then session.closed, and the router closes the connection with 1000.

The test says the translation: translates_sound(), translates_text(). The router answers session.close by itself. With
realtime.answers_close = False, the test does that: ends().
"""

import base64

from fake_router_realtime import Connection

PATH = "/v1/realtime/translations"
APPEND = "session.input_audio_buffer.append"
UPDATE = "session.update"
CLOSE = "session.close"


class TranslationConnection(Connection):
    session_type = "translation"
    first_settings = {"audio": {"input": {"transcription": None}, "output": {"language": "en"}}}
    sound_event = APPEND

    def translates_sound(self, sound):
        self.says("session.output_audio.delta", delta=base64.b64encode(sound).decode())

    def translates_text(self, text):
        self.says("session.output_transcript.delta", delta=text)

    def ends(self):
        self.says("session.closed")
        self._http.close(1000, "")

    def take(self, event, realtime):
        super().take(event, realtime)
        if event["type"] not in (APPEND, UPDATE, CLOSE):
            self.error("realtime_translation_setting_refused", realtime.own_words)
        elif event["type"] == CLOSE and realtime.answers_close:
            self.ends()
