# 朗讀、語音輸入和決策

這一份給 Coding Agent。三種功能專案都已經有了，你只要寫網頁：載入 `stage/ai.js`，再呼叫它。不要自己接 AI 服務，也不要自己加後端。

先讀 `stage/ai.js` 開頭的說明。用法、上限、`code` 和按鈕的例子都在那裡。這一份只寫那裡沒有的。

## 用哪一種

| 學生說 | 用 |
|---|---|
| 「按一下就念出景點介紹」 | 朗讀：`ai.speak` |
| 「點心訂單可以用說的」 | 語音輸入：`ai.listen`。文字先放進輸入框，讓使用者看過、改過再送出 |
| 「有人留言，馬上分成問題、稱讚或抱怨」 | 決策：`ai.choose`。是或不是用 `ai.yesNo`，從低到高打分數用 `ai.score` |
| 「店長會跟客人聊天」「幫我推薦」 | 要寫出一段回答，所以問 agent：`references/ask-agent-from-page.md` |

有固定算法的事用一般程式，例如算總價或找關鍵字。

## 規則

- **使用者做了動作才呼叫**，例如按按鈕或送出留言。每次呼叫都會用掉額度，所以打開網頁、計時器和 `db.watch` 都不可以呼叫。
- **等待時，按鈕顯示「處理中…」，而且不能按。** 朗讀的「停止」按鈕例外：等待時也要能按，用 `ai.stopSpeaking()`。
- **失敗時顯示 `e.message`，然後停下來。** 它已經是中文說明，也寫了下一步。要不要再試，由使用者自己按。網頁的其他部分照常能用。
- **先告訴使用者**，寫在按鈕旁邊，按以前就看得到：
  - 朗讀：這是「AI 語音」。
  - 語音輸入：錄音會送到 AI 服務轉成文字。錄音時還要顯示「正在錄音」。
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

三種功能都要用課堂金鑰。**金鑰由學生自己連結或貼上，你不讀 `.env`。** VCStage 用哪一把，看 agent 來源（`agent-source.json`，沒有這個檔案就是 Agent Builder）：

- **PEAS**：先用學生在「連線設定」第 3 步按「連結」拿到的。沒有連結或它不能用時，才用 `.env` 的 `VCR_API_KEY`。
- **Agent Builder**：只用 `.env` 的 `VCR_API_KEY`。

`code` 是 `key_missing` 或 `key_rejected` 時，用 PEAS 的學生到第 3 步按「連結」，再回到網頁按一次。用 Agent Builder 的學生自己做：

1. 到 <https://ai.vanscoding.com/portal> 輸入老師的邀請碼，按「複製 API Key」。
2. 打開 `.env`，貼在 `VCR_API_KEY=` 的後面，存檔。沒有這一行時，重新執行 `uv run app`，VCStage 會加上。
3. 回到網頁再按一次。不用重開 VCStage。

每次上課都要重新連結，或換新的金鑰。下課後金鑰會停，三種功能也會停，這不是程式壞了。貼上的金鑰只放在 `.env`，不要寫進網頁或其他檔案。學生把金鑰貼到聊天裡時，不要用它，請他自己貼進 `.env`。

`code` 是 `not_open` 時，請學生問老師。改程式沒有用。VCStage 照老師的設定選模型：老師選「學生自選」時，語音輸入和決策用老師開放的第一個模型。朗讀只能用 `shell/ai_speak.py` 裡的 `MODEL`，老師沒有開放它時，朗讀就不能用。

## AI 服務的完整文件

寫網頁時不用讀。要改 `shell/ai.py`、`shell/ai_access.py`、`shell/ai_speak.py`、`shell/ai_listen.py` 或 `shell/ai_decide.py` 時才讀：<https://github.com/mz038197/vans_coding_router/blob/master/docs/openapi/chat-completions-and-responses.openapi.yaml>
