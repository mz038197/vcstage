# 即時口譯 goes through VCStage, and the router ends it

Status: accepted (VC-600). Vans agreed to the rules on 2026-12-26, from a summary in a comment on VC-600. The commander decided the details that are not in the summary. It adds a function to ADR 0012. When this ADR names no difference, 即時口譯 follows ADR 0015 (即時字幕) and ADR 0016 (即時通話).

The page of the student must be able to let a person speak one language while another person hears a different one. For example, a guide speaks Chinese and a visitor hears English. The router has an entry for this, `/v1/realtime/translations`. OpenAI bills it by the length of the sound, and silence costs as much as speech.

## The decision

### The languages

- **One 即時口譯 has one target language.** For two people who speak two languages, the page has one button for each direction. The user stops one direction before the other one starts.
- **The default target language is English.** The page can name one of the 13 languages that OpenAI supports: English, Japanese, Korean, Chinese, Spanish, French, German, Portuguese, Italian, Russian, Hindi, Indonesian and Vietnamese. VCStage also takes `zh-tw`, and uses it as Chinese. For any other language, VCStage gives a Chinese sentence with the list, and does not connect to the router.
- **The page does not name the language of the speaker.** The model finds it.
- **VCStage changes a Chinese translation to traditional characters.** It uses the Python package `opencc` with the setting `s2tw`, which changes the characters and not the words. It changes only the text of the translation, not the sound and not the original words.
- **Then our own rules change some words to the words of Taiwan,** for example 「軟件」 to 「軟體」 and 「土豆」 to 「馬鈴薯」. 「視頻」 usually becomes 「影片」, but 「視頻通話」 becomes 「視訊通話」. 「視頻」 stays after some characters, for example in 「電影視頻」, because the rules cannot always tell it from words such as 「電視頻道」. The rules also change 「臺」 to 「台」, and correct some characters that `s2tw` chooses wrong, for example 「頭髮幹」 to 「頭髮乾」. The rules are in one place. A word that often has another meaning, such as 「文件」 or 「對象」, does not go into them.
- **VCStage converts the whole text of the translation each time, not each new part.** 「头发」 becomes 「頭髮」, but 「头」 and 「发」 alone become 「頭發」.

### The sound and the words

- **The page plays the translated sound and shows the translated text.** The page can turn the sound off. The cost stays the same.
- **The original words are off.** The page can turn them on, for an extra US$0.017 a minute.
- **The student cannot choose the voice.** It follows the tone and the pitch of the speaker.
- **The user knows what happens.** Next to the button, the page says 「聲音會送到 AI 服務翻譯。翻譯是 AI 語音，會模仿說話的人的語氣。」 After the start, the page shows 「正在口譯」, at the longest until the microphone is off.
- **VCStage saves no sound and no words.**

### The start and the end

- **Only a click of the user starts it,** and a stop button is there the whole time.
- **A stop waits at most half a second for the last sound of the microphone, and then turns it off. The last translation still plays.** VCStage waits at most 8 seconds for the last sound and text. The page then plays all the speech that it has, but it shortens a long silence: when more than half a second of sound waits, it plays only the first half second of a silence. A second click on stop ends the sound at once.
- **The router counts the time, not VCStage.** It ends a translation after 15 minutes, after 15 minutes of sound, or after 3 minutes without new translated text.
- **One at a time for each VCStage that runs.** 語音輸入, 即時字幕, 即時通話 and 即時口譯 do not run together, because all four use the microphone. The later one gets `busy` at its start. One exception is 語音輸入 at another address or in another browser profile: both can start, and the recording gets `busy` at its end if 即時口譯 still runs then. At another address or in another browser profile, each of the four can also start after VCStage ended the 即時口譯, while the page still plays the last translation. After a stop, VCStage ends it when it has the last sound and text, at most about 9 seconds later. The microphone is then already off. After an automatic end, the page turns the microphone off at most about half a second after it gets the end.
- **朗讀 in the same page stops when 即時口譯 starts, and cannot start there until the last translation ends.** Another page of this VCStage cannot start 朗讀 while VCStage runs the 即時口譯. It can start one until VCStage starts the 即時口譯, and again after VCStage ended it, while the page still plays the last translation. The microphone could hear the 朗讀, and the model would then translate it. A 朗讀 that already plays in another tab continues.

### The model

- **The teacher chooses the model on the shelf 即時口譯 of the router.** We tell the teacher to check `openai@gpt-realtime-translate`.

## Considered options

- **Both directions at the same time.** Not now: it needs two connections, and the router permits one translation for each person.
- **Show the simplified characters.** Rejected: the students and their visitors in Taiwan read traditional characters.
- **The setting `s2twp`, which also changes the words.** Rejected: it does not look at the meaning. In a test with `opencc` 1.4.2 on 2026-12-26, 「他在找对象」 became 「他在找物件」, 「法律程序」 became 「法律程式」, and 「请在文件上签字」 became 「請在檔案上簽字」. It did not change 「土豆」. A word of China is usually still clear to the reader, but a wrong word can change the meaning.
- **No Chinese as the target language.** Rejected: a visitor could then not speak to the student.
- **Show the original words from the start.** Rejected: the cost becomes one and a half times as much.
- **End the sound at once at the first stop.** Rejected: the last sentence is then lost.
- **A second time limit in VCStage.** Rejected: the router already has the limits, and they also hold when the page has a mistake.

## Consequences

- One minute costs US$0.034. So 15 minutes for each of 30 students cost about US$15, or about US$23 with the original words. A user can start again, so the total has no limit.
- A person has one translation at a time, on all computers. A new one on another computer ends the old one when OpenAI takes the new one.
- When the person speaks the target language, there can be no sound and no text. After 3 minutes without new translated text, it ends.
- VCStage gets no new Python package. 即時口譯 uses `opencc` and the word list that 即時字幕 already uses, in `shell/taiwan.py`. On a computer that cannot install `opencc`, the translation stays as OpenAI gives it. The conversion can still choose a wrong character. A word of China that is not in our list stays, for example 「项目」 as 「項目」. We add a word to the list when we see it often.
- When the prompt log of the class session is on, the teacher can read the translated text. The original words are there only when the page turns them on.
- When the class session ends, the router ends the translation at its next check. It checks every 15 seconds.
- The shipped starter template of the router has no model for 即時口譯. The teacher must check one before the students can use it.
- In this change, `SETUP.md` gets the advice that the listener uses headphones, and a sentence about what the teacher can read.
- We tried 即時口譯 from VCStage on 2026-12-26, with a fake microphone and the real router. Chinese to English, English to Chinese and Chinese to Japanese worked. The Chinese translation had traditional characters and words of Taiwan. After a stop, after a simulated loss of the microphone, and after 3 minutes without new translated text, the microphone went off and the page showed the reason. We did not try the end after 15 minutes or the end of the class session.
- In that test, 即時口譯 ended 24 seconds after the click on stop, and 23 seconds after the simulated loss of the microphone. After that loss, about 22 seconds of sound came in about 5 seconds, but the rest of the translation was less than two sentences. So most of that sound was probably silence. We did not measure its level in that test. Before the stop, the sound came as fast as it plays, so the translation did not become later and later. The page now shortens a long silence. After a break of the network, this also makes the delay shorter: each long silence reduces it, down to about half a second. While there is only speech, the delay stays. We tried this in Chrome with a fake router that sent 3 seconds of speech and 18 seconds of silence after the stop. 即時口譯 ended about 5 seconds after the click, not 22 seconds, and all the speech played. Then we tried it one time with the real router, from Chinese to English. After the click on stop, about 18 seconds of sound came in about 4 seconds: about 3.5 seconds of speech, and then about 14 seconds of silence. 即時口譯 ended about 5 seconds after the click, and all the speech played. A new one started about 2 seconds after the next click.
