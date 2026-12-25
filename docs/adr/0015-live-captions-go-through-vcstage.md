# 即時字幕 goes through VCStage, and VCStage ends it

Status: accepted (VC-595). Vans agreed to the rules on 2026-12-26 (comment 11450 on VC-595). It adds a fourth function to ADR 0012, and it uses the 課堂金鑰 as in ADR 0014.

The page of the student must be able to show words while a person speaks, for example during a talk in front of the class. 語音輸入 cannot do this: it gives the text only after the recording stops. The router has an entry for captions, `/v1/realtime` with `intent=transcription`. It is a WebSocket that stays open. The router ends a forgotten 語音對話 or 即時口譯 by itself, but it has no such limit for captions. The price of `gpt-live-transcribe` was US$0.017 for one minute on 2026-12-26. So 15 minutes for each of 30 students cost about US$7.65.

## The decision

### The path

- **The page calls `stage/ai.js`, and VCStage holds the connection to the router.** The page sends the sound to VCStage. It gets the words, and a message at the start and at the end. It never gets the 課堂金鑰.
- **VCStage uses the same key as for 朗讀** (ADR 0012 and ADR 0014), and only this computer can use the entry (ADR 0007). Classmates who open the page on another computer do not see the captions.
- **VCStage gets the Python package `websockets`.** The stage server needs a WebSocket package to accept a WebSocket, and it had none before. VCStage uses the same package to connect to the router. A project gets the package with 更新 VCStage.

### The start and the end

- **Only a click of the user starts 即時字幕.** A stop button is there the whole time.
- **It ends by itself after 15 minutes, or after 3 minutes without new words.** VCStage counts the time, not the page. So a mistake in the page of the student cannot take the limit away. VCStage also limits the length of the sound that it sends.
- **It ends at once when the page closes or loads again.**
- **After a lost connection, or an error that ends the connection, it stops.** When only one part fails, it goes on. There is no automatic retry after the start. Before the start, VCStage tries another key or model only when the router refused the first one (ADR 0014). The page shows the reason, and the words that are on the page stay. The user can start again.
- **One 即時字幕 at a time for each VCStage that runs, and not together with 語音輸入,** because both use the microphone. A second 即時字幕 gets `busy` at its start. When 即時字幕 and 語音輸入 are at the same address in one browser profile, the second one also gets `busy` at its start. In other cases, VCStage does not know about a recording before it ends. So both can start, and the recording gets `busy` at its end if 即時字幕 still runs then. 朗讀 can play at the same time, but the microphone can hear it, and its words can then be in the captions.

### The words

- **The language is Chinese of Taiwan, with English words in it.** The page can name other languages. It can also give names that are hard to hear, such as names of places and persons.
- **VCStage changes the words to the traditional characters of Taiwan.** In the first hands-on test, the AI service gave simplified and traditional characters in one text. VCStage uses the Python package `opencc` with `s2tw`, which changes only characters. Then a short list of our own changes some words, for example 「軟件」 to 「軟體」, and 「臺」 to 「台」. Our own rules also correct some characters that `s2tw` chooses wrong. For example, `s2tw` changes 「这只能用一次」 to 「這隻能用一次」, and our rules make it 「這只能用一次」. VCStage changes the draft and the final text. It does this only when the languages have `zh-tw`, and no Japanese and no other Chinese. `shell/ai_captions.py` has the list of these languages. The conversion would damage their characters. A name in the keywords stays as the page wrote it, if it has more than one character and `shell/taiwan.py` finds no simplified character in it. This check is not exact: 「体育」 stays, but 「啓聰」 becomes 「啟聰」.
- **Words that are on the page can still change,** for example when the final text of a part comes. VCStage finds the pauses and tells the router where a part ends, because `gpt-live-transcribe` does not find them.
- **VCStage saves no sound and no words.** The page can have a button that saves the words in the database. Only a click of the user saves them.
- **The user knows what happens.** Next to the button, the page says 「聲音會送到 AI 服務轉成字幕」. It also asks the user to wait for 「正在聽」 before the user speaks, because the words before that are lost. While it runs, the page shows 「正在聽」. In this change, `SETUP.md` also gets a sentence that the teacher can possibly read the words.

### The model

- **The teacher chooses the model, on the shelf 即時字幕 of the router.** With 自動, VCStage sends `vcr-auto`. With 學生自選, it uses the first OpenAI model in the list, because the router gives captions only with an OpenAI model.
- **When no such model is open, the page tells the user to ask the teacher.**
- **We tell the teacher to put `openai@gpt-live-transcribe` first.** `openai@gpt-transcribe` can also be on this shelf, but it gives words only after a part of the speech is committed, for example at a pause.

## Considered options

- **The page connects to the router.** Rejected: a WebSocket of a browser cannot send an `Authorization` header. So the key would be in the address, and everybody who opens the page could read it.
- **Many short recordings through 語音輸入.** Rejected: the words come only after each part, and a cut can go through a word.
- **The limits in the router.** Not now: VC-595 does not change the router.
- **Leave the characters as they come.** Rejected after the first hands-on test: simplified characters were on the page.
- **`s2twp` of `opencc`, which also changes words.** Rejected: it does not look at the meaning. With `opencc` 1.4.2, 「法律程序」 becomes 「法律程式」, and 「请在文件上签字」 becomes 「請在檔案上簽字」.
- **No limit, only a stop button.** Rejected: a forgotten page would cost money as long as the connection stays open.

## Consequences

- The router does not check the key again while captions run. So 即時字幕 that runs at the end of the class session can go on, at most until the limit of 15 minutes. A new one cannot start.
- When the prompt log of the class session is on, the router records the words. The teacher can read them.
- The shipped starter template of the router has no model for 即時字幕. When the class session has no OpenAI model on this shelf, the teacher must check one before the students can use it.
- VCStage names `zh-tw` and `en` as the languages when the page names none.
- `s2tw` expects simplified text, but the AI service also gives traditional text. So it can damage a correct word, for example 「余先生」 to 「餘先生」. It can also choose the wrong character for simplified text. Our rules correct only some of these cases. Often the same characters can have two meanings. We also leave some known errors, for example 「准許」, which becomes 「準許」. For example, 「还没干」 becomes 「還沒幹」, also when the speaker means that something is not dry. Our rules correct it only after some words for things that can be dry, for example 「衣服」. Only short words such as 「还」 or 「已经」 can be between them. Some characters before the word, for example 「洗」, stop the rule. Our rules look only at the characters near the word, so they can also be wrong. A name in the keywords prevents this for that name, with the two conditions in "The words". But the name also wins inside a longer word: with the keyword 「余先生」, 「其餘先生」 becomes 「其余先生」.
- `opencc` 1.4.2 has no ready package for Windows ARM and for Python 3.15 or newer, for example. `pyproject.toml` leaves it out in these two cases. Then 即時字幕 works, but the words are as the AI service gives them.
