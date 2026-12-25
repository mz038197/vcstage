"""What only 即時字幕 has on the WebSocket of the fake router (fake_router_realtime.py): intent=transcription.

The test says the words: words(), final(). The router answers a commit by itself, also when it says no words.
"""

from fake_router_realtime import Connection

INTENT = "transcription"
TRANSCRIPT = "conversation.item.input_audio_transcription."


class CaptionsConnection(Connection):
    session_type = "transcription"
    first_settings = {"audio": {"input": {
        "transcription": {"model": "fake-captions"}, "turn_detection": {"type": "server_vad"}}}}

    def __init__(self, http, changed):
        super().__init__(http, changed)
        self.items: list[str] = []   # the parts that VCStage committed

    def committed(self, count):
        """Wait until VCStage committed this many parts."""
        self.wait_for(lambda: len(self.items) >= count)

    def words(self, item, text):
        self.says(TRANSCRIPT + "delta", item_id=item, content_index=0, delta=text)

    def final(self, item, text):
        self.says(TRANSCRIPT + "completed", item_id=item, content_index=0, transcript=text)

    def take(self, event, realtime):
        if event["type"] != "input_audio_buffer.commit":
            super().take(event, realtime)
            return
        before = self.items[-1] if self.items else None
        item = f"item_{len(self.items) + 1}"
        self.says("input_audio_buffer.committed", item_id=item, previous_item_id=before)
        self.items.append(item)
        self.keep(event)
