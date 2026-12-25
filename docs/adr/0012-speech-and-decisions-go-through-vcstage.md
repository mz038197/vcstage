# 朗讀, 語音輸入 and 決策 go through VCStage to the router

Status: accepted (VC-476). Vans agreed to the decisions on 2026-12-23. ADR 0014 amends it: with PEAS, a linked key goes before the key in `.env`. With 學生自選, the model is not `vcr-auto`. It also changes the rule about the retry: VCStage sends a request again only when the router refused the key or the model, before a model started. ADR 0015 adds a fourth function, 即時字幕, with limits of its own. ADR 0016 adds 即時通話. ADR 0018 adds 即時口譯.

The student's page must be able to speak a text, to hear the user, and to make a small decision. The classroom router `vans_coding_router` has an entry for each. Each entry needs a key of the router. For a student, that is the 課堂金鑰. A page cannot keep a secret. So the page calls `stage/ai.js`, VCStage sends the request to the router with the 課堂金鑰, and the page gets only the result. The Coding Agent writes only the page, as with `agent.ask` (ADR 0008).

## The decision

### The path

- **VCStage has the entries, and the project has them from the start.** The Coding Agent does not write its own connection to the router.
- **The page never gets the 課堂金鑰.** The key is also never in git, in a log or in an error text.
- **The entries accept only this computer (ADR 0007).** They use the key of the student. A classmate on another computer sees a Chinese sentence, and the rest of the page works.
- **The model is always `vcr-auto`.** So the teacher chooses the models on the page of the router. The model choice of the class session must not be 學生自選, because the router then refuses `vcr-auto`. We tell the teacher to choose 自動.

### The functions in `stage/ai.js`

- 朗讀: `ai.speak(text)` returns when the sound starts. `ai.stopSpeaking()` stops the sound, also while VCStage prepares it. If the stop comes before the sound starts, `ai.speak` returns without a sound and without an error.
- 語音輸入: `ai.listen()` starts to record, and `stop()` returns the text.
- 決策: `ai.yesNo`, `ai.choose` and `ai.score`. Each answer also has a 把握 from 0 to 1, so the page can say 不確定.

### The 課堂金鑰

- **It is `VCR_API_KEY` in `.env`.** When `.env` does not have this line, `uv run app` adds it, empty and with a Chinese explanation. It never changes a value that is there. So an old project also gets the line.
- **VCStage reads `.env` again for each call.** The student gets a new key for each class session, and does not start VCStage again.
- **The address of the router is in the program.** The student does not fill it in.

### The rules

- **Only an action of the user starts a call,** such as a button or a sent message. A page does not call when it opens, and not from a timer.
- **A limit for each call:** 1000 characters for 朗讀, 60 seconds for a recording, 4000 characters for a 決策, and a wait of 60 seconds. The numbers are estimates.
- **One call at a time for each of the three.** A second one gets an error at once. There is no automatic retry.
- **The page can save the result of a 決策 in the row that the user just added.** It must not delete, hide or change other data because of the result. A person must do that.
- **The user knows what happens.** The page says that the recording goes to an AI service, shows when it records, and marks the sound as an AI voice. VCStage does not save the recording.

### The voice

- **The voices and the sound format are in one place in the back end.** The router does not translate them between models. The list has four voices, and `Kore` is the default. The page can also describe the tone.
- **For now they fit only `openrouter@google/gemini-3.8-flash-tts`,** with `wav`. Vans tried it on 2026-12-23 and decided to use it.
- **VCStage checks that the answer of a 朗讀 is really sound.** The router can answer with HTTP 200 and put an error text in the place of the sound.

## Considered options

- **The Coding Agent connects each project to the router, with a text in the vcstage skill.** The ticket said this first. Rejected: each project would have its own version of the key and error rules without tests, and 恢復原本的 takes changes in `shell/server.py` away (ADR 0011).
- **The page calls the router.** Rejected: everybody who opens the page could read the key.
- **An MCP tool.** Rejected: that is for an agent, not for a page.
- **Only the OpenAI models for 朗讀.** The ticket said this first. Rejected: OpenAI stops all its models for `/v1/audio/speech` on 2027-01-06.
- **The router translates voices and formats.** Not now: Vans chose on 2026-12-22 to use only the Google model first and not to change the router.

## Consequences

- When the router uses another model for 朗讀, the voices and the format can be wrong, and 朗讀 can fail. The teacher then checks only the Google model again. To support another model, we publish a new list, and the student updates VCStage.
- When the class session ends, the key stops, and so do the three functions. The rest of the project works.
- When the prompt log of the class session is on, the router records the text of a 朗讀, the text of a 語音輸入 and a summary of a 決策. The teacher can read them.
- `stage/ai.js` is a 範本檔案 (ADR 0011).
