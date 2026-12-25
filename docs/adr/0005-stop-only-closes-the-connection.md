# Stop only closes the connection; the platform may finish the reply

Status: accepted. ADR 0014 amends it: what this ADR says about the platform and about the 我的工具 calls is only for Agent Builder. With PEAS too, the screen stops at once and shows the mark 「（已停止）」, the next message goes to the same Session, and that message has the note. After the student opens the Session again, the note can be missing.

When the student clicks 停止, VCStage stops the screen and closes its `run_sse` connection to the Agent Builder platform. That is all it can do on the platform. The platform API v1.2.2 has no endpoint to cancel a run. Ch.14 lists only `CancelledError` ("用戶端斷線或請求被取消") and does not say if the run continues or if the reply goes into the Session.

停止 also ends the 我的工具 calls of that reply that wait for the student, because VCStage runs those tools itself (ADR 0006, VC-410).

So we design for the worst case: the platform finishes the run in the background and saves the full reply in the Session. The mark 「（已停止）」 is only on the screen and VCStage does not save it. When the student opens the Session again, the 對話記錄 can show the full reply, not the part that the student saw. The next message after 停止 goes to the same Session.

## Considered options

- **Wait for a cancel API.** Rejected: there is none, and students need 停止 now.
- **Start a new Session after each 停止,** so a reply that finishes late cannot mix with the next message. Rejected: the agent then forgets the whole chat, which is worse than a late reply.
- **Save the 停止 point on the student's computer and cut the 對話記錄 there.** Rejected: ADR 0002 keeps no chat data on the student's computer.

## Consequences

- A reopened Session can show more text than the student saw before 停止. That is expected behaviour, not a bug.
- The test on the real server (VC-107, 2026-12-10, App 76 in Space 2) gave these results:
  - The screen stopped at once. No text came after the click.
  - A reopened Session has the student's message of each stopped turn, but no agent reply for it. It has no full reply and no part. We checked 30 seconds after 停止 and again some minutes later.
  - A message sent right after 停止 works with no error. The send button was ready 77 ms after the click. The agent remembers the chat: it gave the 暗號 from the stopped turn.
  - The agent sees each stopped turn as a question with no answer. So its next reply also answers the stopped questions. In the test, the reply to "what is the 暗號" first wrote the two articles of the two stopped turns, then gave the 暗號.
- So the worst case of this ADR did not occur: the platform did not save the reply. The 對話記錄 shows less than the student saw, not more. The decision stays the same. We did not check if the platform finishes the run in the background, because the API shows no run status.
- After 停止, the next message to the agent has one short note, so the agent does not answer the stopped questions (VC-108). The 對話記錄 does not show this note.
- The test on the real server (VC-111, 2026-12-10, App 76 in Space 2) gave these results:
  - The platform accepts the note as a second part. But the agent does not read that part. It wrote the stopped article again.
  - So VCStage sends the note, a blank line and the student text in one part.
  - We stopped two turns in a row. With the first note text, the agent still answered the last stopped question.
  - So the note now says that every stopped question above needs no answer. This includes the last stopped question.
  - With this note text, the 4 checks of VC-111 passed.
