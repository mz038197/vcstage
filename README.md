# VCStage

Agent Builder 學生專案範本。

這是一個在你自己電腦上執行的網頁程式。

- 左邊：選單。之後放你專案的頁面。
- 中間：舞台。它顯示 `stage/index.html`。之後你會用 AI 寫程式工具，把舞台改成你自己的專案。
- 右邊：和你在 Agent Builder（神通）平台做的 agent 對話。agent 的設定也在這裡：按對話框右上角的狀態按鈕。

你的 agent 可以透過 MCP 修改 `stage/` 裡的檔案。檔案一改，舞台會自動重新載入。

對話都存在平台上，不存在你的電腦裡。對話框上方的清單列出你在這個 App 的所有對話：

- 選一個舊的對話，就可以接著聊。agent 記得那個對話前面的內容。
- 「+ 新對話」：開始新的對話。第一句話會變成這個對話的名稱。
- 「刪除」：從平台刪掉目前的對話，刪了就救不回來。要連按兩次才會刪。

## 開始使用（三步）

1. 安裝 uv。在 Windows PowerShell 執行：

   ```powershell
   powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
   ```

   macOS 或 Linux 執行：`curl -LsSf https://astral.sh/uv/install.sh | sh`。裝好後，關掉終端機再打開一次。

2. 在這個資料夾執行：

   ```powershell
   uv run app
   ```

   瀏覽器會自動打開 <http://127.0.0.1:8790/>。沒有自動打開，就自己貼這個網址。要結束時，在終端機按 `Ctrl+C`。

3. 第一次打開時，右邊會自動顯示「Agent 設定」。完成 5 個步驟：
   1. 登入 Agent Builder（Base URL、Email、密碼）。
   2. 選擇 Space 和 App（你的 agent）。
   3. 授權 MCP Server 和 API 工具：點每一個「授權」或「重新授權」。先在同一個瀏覽器登入平台，否則平台會回 401。授權完按「重新檢查」。每一項都顯示「正常」就好了。顯示「工具故障」時，授權沒有問題，請告訴老師。
   4. 把 Instruction 那一行貼到你的 agent（見下面）。
   5. 送出測試訊息，看到回覆就完成了。

密碼只放在程式的記憶體裡，不會存檔。程式重新啟動後，右邊的對話框會請你再輸入一次密碼。
Base URL、Email、Space ID、App ID 會存到 `.env`。`.env` 不會進 git。

## 把 Instruction 加到你的 agent

1. 在 Agent Builder 平台打開你的 agent。
2. 找到 Instruction 欄位。
3. 把下面這一行貼到最前面：

   ```
   開始前，先用 MCP 讀取專案的 stage/AGENT.md，依照裡面的規則修改舞台資料。
   ```

4. 儲存。

`stage/AGENT.md` 告訴 agent：舞台顯示什麼、可以改哪些檔案、資料的格式、哪些檔案不可以改。請把裡面 `【】` 的地方改成你自己的專案。

## 在左邊選單加一頁

1. 在 `stage/` 裡新增一個 HTML 檔，例如 `stage/about.html`。
2. 在 `stage/pages.json` 加一行：

   ```json
   [
     {"title": "舞台", "file": "index.html"},
     {"title": "關於", "file": "about.html"}
   ]
   ```

3. 存檔。左邊選單會自動多出「關於」。

`file` 是 `stage/` 裡的路徑：
- 可以用中文、英文、數字、空格和 `_ - .`。
- 不可以用全形標點（例如 `（）`、`，`）、全形空格和 emoji。
- 用 `/` 分資料夾，例如 `pages/關於.html`。
- 不可以有 `..`，也不可以用 `/` 開頭。

不合規則的那一行不會出現在選單。`pages.json` 格式錯了，選單只會顯示「舞台」。

## 資料夾

```
shell/        老師的殼層，學生不用改
stage/        你的區域
  index.html  舞台頁面
  pages.json  左邊選單的頁面清單
  AGENT.md    給 agent 讀的規則
  data/       舞台讀的資料（agent 改這裡）
```

## 給老師

- 第 3 步的清單來自平台（API 文件 Ch.8 `GET /api/v1/identity/oauth/connectable`）。學生帳號只要是這個 Space 的成員就讀得到，不用 Admin。在平台上新增要授權的 MCP Server 或 API 工具，學生按「重新檢查」就會看到。
- 第 3 步會檢查每一項授權還能不能用，原因見老師 repo 裡的 `docs/adr/0003`。MCP Server 用健康檢查（Ch.17）。API 工具會真的呼叫一次「不用輸入的 GET 工具」（Ch.19）。沒有這種工具的 API，只會顯示「已授權過」。
- 對話清單和對話記錄都向平台讀取（API 文件 Ch.15），原因見老師 repo 裡的 `docs/adr/0002`。新對話以學生的第一句話命名。第 5 步測試用的對話，回覆完就會刪掉。
- 測試：`uv run pytest`。
- 其他電腦要連進來：`uv run app --host 0.0.0.0`。改連接埠：`--port 8800`。不要自動開瀏覽器：`--no-browser`。
- 模擬模式：不連學校伺服器，用假資料試用介面。登入時什麼都可以填。對話會回固定的文字，並改 `stage/data/example.json`，讓你看到舞台自動更新。畫面左邊會顯示「模擬模式」。

  ```powershell
  $env:MITAC_MOCK="1"; uv run app
  ```

  模擬模式的程式碼在 `shell/mock.py`，和 `shell/server.py` 裡標了「模擬模式」的幾行。不需要時，可以整段刪掉。

## 致謝

介面的版面和樣式（左側選單、右側對話欄、可拖曳寬度、可收起的欄位、對話紀錄樣式）改自
[Waku](https://github.com/ShenSeanChen/waku-agent)，作者 Sean Chen，MIT 授權。詳見 `NOTICE`。
