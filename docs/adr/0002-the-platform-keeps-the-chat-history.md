# The platform keeps the chat history, not the student's computer

Status: accepted. ADR 0014 amends it: this ADR is only for Agent Builder. VCStage keeps the chats of PEAS on the student's computer. ADR 0021 (proposed) adds the 圖片 of the student to the 對話記錄.

VCStage saves no chat messages on the student's computer. The Agent Builder platform already keeps every Session with all its events (Ch.15), and the agent runs there, so the platform is the only record. To show a chat, VCStage reads it from the platform: the 對話清單 comes from `GET …/apps/{app}/users/{user}/sessions`, and the 對話記錄 of one Session from `GET …/sessions/{id}/events`. On start, on F5 and on an App change, VCStage opens the Session with the newest `lastUpdateTime`, so it does not even save the current Session id.

This is the opposite of PEAS (`peas-agent-runtime`, `sessions/*.jsonl`). Do not copy the PEAS way here: in PEAS the agent runs on the student's computer and the JSONL file is its memory. In VCStage a local copy would only drift away from the platform.

## Considered options

- **A local file of messages and the Session id** (`.vcstage/chat.json` or a SQLite file). Rejected: two copies of one chat, and Sessions started on the platform web page would be missing.
- **Only the current Session id on disk.** Rejected: the newest `lastUpdateTime` gives the same result with no file.

## Consequences

- A test on the real server (2026-12-07, App 74) showed both parts work. The events come back in full. When the student sends a message in an old Session, the agent remembers the earlier messages of that Session.
- The 對話記錄 keeps only the student's text (`author == "user"`), the 圖片 of the student, and the agent's text parts. It drops `thought` parts, `functionCall`, `functionResponse`, empty events and the text that the platform adds for each 圖片. A `functionResponse` also has `role` `"user"`, so the filter uses `author`.
- Sessions made on the platform web page also show in the 對話清單.
- Without the platform there is no chat history. That is acceptable: without the platform there is no agent either.
