# 朗讀、語音輸入、即時字幕、即時通話、即時口譯和決策

這一份給 Coding Agent。六種功能專案都已經有了，你只要寫網頁：載入 `stage/ai.js`，再呼叫它。不要自己接 AI 服務，也不要自己加後端。

先讀 `stage/ai.js` 開頭的說明。用法、上限、`code` 和按鈕的例子都在那裡。這一份只寫那裡沒有的。

## 用哪一種

| 學生說 | 用 |
|---|---|
| 「按一下就念出景點介紹」 | 朗讀：`ai.speak` |
| 「點心訂單可以用說的」 | 語音輸入：`ai.listen`。文字先放進輸入框，讓使用者看過、改過再送出 |
| 「上台報告時，我說的話馬上出現在畫面上」 | 即時字幕：`ai.captions` |
| 「客人打電話給店長訂點心，用說的就好」 | 即時通話：`ai.call` |
| 「我說中文，外國遊客馬上聽到英文」 | 即時口譯：`ai.interpret` |
| 「有人留言，馬上分成問題、稱讚或抱怨」 | 決策：`ai.choose`。是或不是用 `ai.yesNo`，從低到高打分數用 `ai.score` |
| 「店長會跟客人聊天」「幫我推薦」 | 要寫出一段回答，所以問 agent：`references/ask-agent-from-page.md` |

語音輸入、即時字幕和即時口譯都是聽人說話，看字要去哪裡，和要不要換成別的語言：

- 字要**放進輸入框**再送出：用語音輸入。說完才一次給文字，最多 60 秒。
- 字要**一直顯示**給人看：用即時字幕。一邊說，字一邊出現，最多 15 分鐘。字和說的話是同一種語言。
- 要變成**別的語言**：用即時口譯 `ai.interpret`。一邊說，對方一邊聽到翻譯的聲音，也看到譯文，最多 15 分鐘。

即時口譯只翻譯，不會回答。要 AI 回答時，看下面。

使用者要和一個角色對話時，看是用聲音還是打字：

- **用聲音**來回說，而且要馬上回答：用即時通話 `ai.call`。它不是學生的 agent：它只知道 `instructions` 寫的，只能用這通電話列出的工具，也不記得上一通。一次最多 15 分鐘。
- **打字**，或要用學生做好的 agent（它的設定和工具）：用 `agent.ask`。要聽到回答時，再用 `ai.speak` 念出來。

看不出是哪一種時，先問學生一句。

有固定算法的事用一般程式，例如算總價或找關鍵字。

## 規則

- **使用者做了動作才呼叫**，例如按按鈕或送出留言。每次呼叫都會用掉額度，所以打開網頁、計時器和 `db.watch` 都不可以呼叫。即時字幕、即時通話和即時口譯自動停止、掛斷或斷線以後也一樣，不可以自己重新開始或重撥：顯示原因，等使用者再按一次。
- **等待時，按鈕顯示「處理中…」，而且不能按。** 「停止」按鈕例外：等待時也要能按。朗讀用 `ai.stopSpeaking()`，即時字幕用 `ai.stopCaptions()`，即時通話的「掛斷」用 `ai.stopCall()`，即時口譯用 `ai.stopInterpreting()`。
- **失敗時顯示 `e.message`，然後停下來。** 即時字幕、即時通話和即時口譯開始以後的原因在 `finished` 的 `message`，也要顯示。它已經是中文說明，也寫了下一步。要不要再試，由使用者自己按。網頁的其他部分照常能用。
- **先告訴使用者**，寫在按鈕旁邊，按以前就看得到：
  - 朗讀：這是「AI 語音」。
  - 語音輸入：錄音會送到 AI 服務轉成文字。錄音時還要顯示「正在錄音」。
  - 即時字幕：「聲音會送到 AI 服務轉成字幕。請等『正在聽』出現再說話」，因為在那以前說的話不會變成字。進行中還要顯示「正在聽」。
  - 即時通話：「聲音會送到 AI 服務。這是 AI 的聲音。建議戴耳機」，因為喇叭的聲音和旁邊的人聲可能打斷 AI。接通後顯示「通話中」。`onMicrophoneOff` 或 `finished` 以後就換掉它，因為麥克風已經關了。掛斷以後，通話還要一下子才結束。不換掉的話，使用者會以為麥克風還開著。
  - 即時口譯：「聲音會送到 AI 服務翻譯。翻譯是 AI 語音，會模仿說話的人的語氣。」也請使用者等「正在口譯」出現再說話，並建議聽的人戴耳機，因為麥克風可能聽到喇叭的翻譯，又翻譯一次。進行中還要顯示「正在口譯」。麥克風一關（`onMicrophoneOff`）就換掉它，因為最後的聲音可能還在播，使用者會以為麥克風還開著。
- **即時字幕、即時通話和即時口譯的字，使用者按了才存。** VCStage 不存聲音和文字。學生想留下來時，做一個「存起來」按鈕，按了才存進資料庫。
- **即時通話、即時字幕、即時口譯和語音輸入不可以同時用**，因為都要用麥克風。第二個的 `code` 是 `busy`。
- **即時口譯一次一個方向。** 兩個人說不同的語言時，放兩個按鈕，一個方向一個。要換方向或換語言，先停止，再由使用者按開始。
- **朗讀可以和即時字幕同時用**，但是喇叭的聲音可能變成字幕，所以先告訴學生。**即時通話和即時口譯進行中不可以朗讀**，`code` 也是 `busy`。別的分頁已經在播的朗讀不會因為通話或口譯停下來。決策隨時都能用。
- **決策的結果只可以存進使用者剛新增的那一筆。** AI 會判斷錯，所以不可以照結果自動刪除、隱藏或修改別的資料。這些事由人自己按。

## 例子

### 朗讀

下面的 `id` 就是 `stage/ai.js` 開頭「朗讀」例子裡的變數。把那段程式放在最後的 `<script>` 裡：

```html
<p id="intro">歡迎來到九份。</p>
<button id="speakButton">念出介紹（AI 語音）</button>
<button id="stopButton">停止</button>
<p id="message" role="status"></p>
<script src="ai.js"></script>
```

### 語音輸入

一樣，用「語音輸入」那段例子：

```html
<input id="input" aria-label="訂單">
<button id="talkButton">用說的</button>
<small>錄音會送到 AI 服務轉成文字。</small>
<p id="message" role="status"></p>
<script src="ai.js"></script>
```

錄音會自己停，例如到了 60 秒，或麥克風被拔掉。所以用 `await recording.finished` 決定什麼時候拿掉「正在錄音」，不要只看使用者有沒有按停止。停了以後，再用 `await recording.stop()` 拿文字或錯誤。

### 即時字幕

`stage/ai.js` 開頭「即時字幕」的例子有完整的 HTML 和程式。拿掉每一行開頭的 `//`，整段放進網頁就能用。

報告用別的語言時，加上 `languages`。有難聽懂的人名和地名時，問學生是哪些，放進 `keywords`。

VCStage 會把字轉成台灣繁體，所以網頁不要自己再轉。`languages` 有日文或其他中文時不轉，因為會改壞那些字。名字被轉錯時（例如「余先生」變成「餘先生」），把正確的名字放進 `keywords`。只有一個字的不算。

「存起來」存的是 `captionText.textContent`。先照 `references/change-tables.md` 新增放字幕的資料表，再在按鈕的 `onclick` 用 `db.sql` 新增一筆。

### 即時通話

`stage/ai.js` 開頭「即時通話」的例子有完整的 HTML 和程式：接通、掛斷、雙方的文字、一個「我的工具」、一個網頁的功能、「正在使用：登記點心」和結束的原因。拿掉每一行開頭的 `//`，整段放進網頁。

例子用的「登記點心」是 `tools/order_snack.py`。專案沒有它時，先照 `references/write-tool.md` 做好，或從 `tools` 拿掉它，電話才打得通。

VCStage 會把畫面上雙方的字轉成台灣繁體，所以網頁不要自己再轉。`languages` 有日文或其他中文，或沒有 `zh-tw` 時不轉，字照 AI 服務給的顯示，所以中文可能有簡體字。`ai.call` 沒有 `keywords`，所以名字轉錯時（例如「余先生」變成「餘先生」）不能改正，告訴學生這個限制。工具的值和結果不轉，所以工具可能收到簡體字。

### 即時通話的語言

- AI 平常說台灣中文。要說別的語言時，在 `instructions` 明白寫，例如「你是英文老師，請用英文和我聊天」。只寫「你是英文老師」不算，AI 還是說台灣中文。
- 英文會話只要寫 `instructions`，不用寫 `languages`。
- 日文會話還要寫 `languages: ["ja", "zh-tw"]`，列出雙方會說的語言。漏寫時，使用者說的日文容易寫錯，漢字可能被改壞。
- 其他語言的會話也列出雙方會說的語言，例如韓文是 `["ko", "zh-tw"]`。格式不對時，`code` 是 `wrong_languages`。
- `languages` 不改變 AI 說的語言，所以日文會話的 `instructions` 也要寫「請用日文和我聊天」。
- 使用者說別的語言，或在通話中要求換語言時，AI 不跟著換。學生要讓使用者換時，把這件事寫進 `instructions`，例如「對方要求時，可以換成中文」。
- 語言的規則是給 AI 的指示，不是鎖。AI 偶爾可能沒有照做，VCStage 不檢查。
- 日文會話裡的中文可能是簡體字。先告訴學生，這不是網頁壞了。

### 即時通話的工具

放進 `tools` 以前，先看每一個工具會做什麼：

- **會刪除或大量修改資料的工具，不給通話用。** AI 可能聽錯就動手，例如把「兩個」聽成「四個」，刪掉的資料救不回來。改資料以前先複誦，只是給 AI 的指示，它可能沒照做，VCStage 不檢查。學生要在通話裡刪資料時，告訴學生這個原因，改成在網頁放按鈕，由人自己按。
- 只列這通電話用得到的，不要把全部的「我的工具」都放進去。說話的可能是別人。
- 要讀寫資料，或別的 agent 也要用的事，寫成「我的工具」。只改這個網頁的畫面的事，例如顯示菜單，寫成網頁的功能。
- 工具改了資料時，網頁用 `db.watch` 重新讀資料，再重畫。網頁不會重新整理，通話會繼續。
- 工具改了 `stage/` 裡的其他檔案時（例如存圖片），網頁會重新整理，通話就結束。通話裡不要用這種工具。學生一定要用時，先告訴學生通話會結束。
- 每一個最多 30 秒。網頁的功能超過時，AI 會說沒有做成，但是函式可能還在瀏覽器裡執行，之後才做完。做完以前，同樣的呼叫不會再做。做完以後，AI 可能再呼叫一次。所以函式要做得快，而且做兩次也不會出錯。
- 同樣的呼叫還沒有結果時，不會再做一次。客人可能一次要兩份一樣的時，給工具一個數量的值，例如 `count: int = 1`。

### 即時口譯

`stage/ai.js` 開頭「即時口譯」的例子有完整的 HTML 和程式：兩個方向各一個按鈕、停止、「正在口譯」、譯文和結束的原因。拿掉每一行開頭的 `//`，整段放進網頁就能用。只要一個方向時，拿掉一個按鈕和它的 `onclick`，也從 `startInterpreting` 拿掉它的名字。

- 要翻成別的語言時，改 `to`，按鈕的字也一起改。能用的代碼在 `stage/ai.js` 開頭。學生要的語言不在裡面時，告訴學生不能用，不要自己接別的服務。
- 第一次按停止，最後一句會播完。再按一次就馬上安靜。所以按了停止以後，停止按鈕還要能按。
- 上台說話，不想讓翻譯的聲音蓋過自己時，加上 `sound: false`，只顯示譯文。
- 要同時顯示兩種語言時，加上 `original: true`，用 `onText` 的 `original` 顯示原文。它會多用老師的額度，所以學生要求才打開。
- 翻成中文時，VCStage 會把譯文轉成台灣繁體，所以網頁不要自己再轉。原文不會轉。

「存起來」存的是 `interpretText.textContent`，做法和即時字幕一樣。

### 決策

留言存在 `comments` 資料表，有 `id`、`text` 和可以空白的 `kind`。沒有這個資料表時，先照 `references/change-tables.md` 新增 Migration。

```html
<form id="addForm">
  <input id="commentText" aria-label="留言">
  <button id="sendButton">送出</button>
</form>
<p id="message" role="status"></p>
<script src="db.js"></script>
<script src="ai.js"></script>
<script>
  addForm.onsubmit = async (event) => {
    event.preventDefault();
    const text = commentText.value.trim();
    if (!text) return;
    sendButton.disabled = true;
    sendButton.textContent = "處理中…";
    message.textContent = "";
    try {
      // 先存留言，決策失敗時留言還在
      const { lastId } = await db.sql("INSERT INTO comments (text) VALUES (?)", [text]);
      commentText.value = "";
      const { answer, confidence } = await ai.choose(text, "這是哪一種留言？", ["問題", "稱讚", "抱怨"]);
      const kind = confidence < 0.6 ? "不確定" : answer;
      await db.sql("UPDATE comments SET kind = ? WHERE id = ?", [kind, lastId]);   // 只改剛新增的這一筆
    } catch (e) {
      message.textContent = e.message;
    } finally {
      sendButton.disabled = false;
      sendButton.textContent = "送出";
    }
  };
</script>
```

把握太低時顯示「不確定」，不要把猜的答案當成確定的。`kind` 空白是決策沒有成功，顯示「還沒分類」。

## 課堂金鑰

六種功能都要用課堂金鑰。**金鑰由學生自己連結或貼上，你不讀 `.env`。** VCStage 用哪一把，看 agent 來源（`agent-source.json`，沒有這個檔案就是 Agent Builder）：

- **PEAS**：先用學生在「連線設定」第 3 步按「連結」拿到的。沒有連結或它不能用時，才用 `.env` 的 `VCR_API_KEY`。
- **Agent Builder**：只用 `.env` 的 `VCR_API_KEY`。

`code` 是 `key_missing` 或 `key_rejected` 時，用 PEAS 的學生到第 3 步按「連結」，再回到網頁按一次。用 Agent Builder 的學生自己做：

1. 到 <https://ai.vanscoding.com/portal> 輸入老師的邀請碼，按「複製 API Key」。
2. 打開 `.env`，貼在 `VCR_API_KEY=` 的後面，存檔。沒有這一行時，重新執行 `uv run app`，VCStage 會加上。
3. 回到網頁再按一次。不用重開 VCStage。

每次上課都要重新連結，或換新的金鑰。下課後金鑰會停，六種功能都不能再開始用，進行中的通話和口譯也會結束。這不是程式壞了。貼上的金鑰只放在 `.env`，不要寫進網頁或其他檔案。學生把金鑰貼到聊天裡時，不要用它，請他自己貼進 `.env`。

`code` 是 `not_open` 時，請學生問老師。改程式沒有用。VCStage 照老師的設定選模型：老師選「學生自選」時，語音輸入和決策用老師開放的第一個模型，即時字幕、即時通話和即時口譯用老師開放的第一個 OpenAI 模型。朗讀只能用 `shell/ai_speak.py` 裡的 `MODEL`，老師沒有開放它時，朗讀就不能用。

## AI 服務的完整文件

寫網頁時不用讀。要改 `shell/ai.py`、`shell/ai_access.py`、`shell/ai_speak.py`、`shell/ai_listen.py` 或 `shell/ai_decide.py` 時才讀：<https://github.com/mz038197/vans_coding_router/blob/master/docs/openapi/chat-completions-and-responses.openapi.yaml>

即時字幕（`shell/ai_captions.py`）是 WebSocket，不在那一份裡。讀 <https://github.com/mz038197/vans_coding_router/blob/master/README.md> 裡寫 `intent=transcription` 的部分。即時通話（`shell/ai_call.py` 和 `shell/ai_call_tools.py`）也是 WebSocket，讀同一份的「Voice Conversations」。即時口譯（`shell/ai_interpret.py`）也一樣，讀「Realtime Translation」。
