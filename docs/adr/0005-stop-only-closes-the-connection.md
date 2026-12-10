# Stop only closes the connection; the platform may finish the reply

Status: proposed.

When the student clicks 停止, VCStage stops the screen and closes its `run_sse` connection to the Agent Builder platform. That is all it can do. The platform API v1.2.2 has no endpoint to cancel a run. Ch.14 lists only `CancelledError` ("用戶端斷線或請求被取消") and does not say if the run continues or if the reply goes into the Session.

So we design for the worst case: the platform finishes the run in the background and saves the full reply in the Session. The mark 「（已停止）」 is only on the screen and VCStage does not save it. When the student opens the Session again, the 對話記錄 can show the full reply, not the part that the student saw. The next message after 停止 goes to the same Session.

## Considered options

- **Wait for a cancel API.** Rejected: there is none, and students need 停止 now.
- **Start a new Session after each 停止,** so a reply that finishes late cannot mix with the next message. Rejected: the agent then forgets the whole chat, which is worse than a late reply.
- **Save the 停止 point on the student's computer and cut the 對話記錄 there.** Rejected: ADR 0002 keeps no chat data on the student's computer.

## Consequences

- A reopened Session can show more text than the student saw before 停止. That is expected behaviour, not a bug.
- The real platform behaviour is still unknown. A test on the real server must check two things: does the full reply appear in the Session, and does a message sent right after 停止 work? Write the result here when we know it.
