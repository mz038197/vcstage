# VCStage 設定和使用說明

Agent Builder 學生專案範本。`README.md` 是你自己專案的說明，這個檔案是範本的設定和使用說明。

這是一個在你自己電腦上執行的網頁程式。

- 左邊：選單。之後放你專案的頁面。
- 中間：舞台。它顯示 `stage/index.html`。之後你會用 Coding Agent（例如 Claude Code），把舞台改成你自己的專案。
- 右邊：和你在 Agent Builder（神通）平台做的 Remote Agent 對話。Agent 的設定也在這裡：按對話框右上角的狀態按鈕。

你的 Remote Agent 可以透過 MCP 修改 `stage/` 裡的檔案。檔案一改，舞台會自動重新載入。

對話都存在平台上，不存在你的電腦裡。對話框上方的清單列出你在這個 App 的所有對話：

- 選一個舊的對話，就可以接著聊。Agent 記得那個對話前面的內容。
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

3. 第一次打開時，右邊會自動顯示「Agent 設定」。完成 4 個步驟：
   1. 登入 Agent Builder（Base URL、Email、密碼）。
   2. 選擇 Space 和 App（你的 Remote Agent）。
   3. 授權 MCP 工具和 API 工具：點每一個「授權」或「重新授權」，授權完按「重新檢查」。每一項都顯示「正常」就好了。顯示「工具故障」時，請告訴老師。要換一個帳號授權時，先按「撤銷授權」，再按「確定撤銷？」，然後重新授權。
   4. 送出測試訊息，看到回覆就完成了。

密碼只放在程式的記憶體裡，不會存檔。程式重新啟動後，右邊的對話框會請你再輸入一次密碼。
Base URL、Email、Space ID、App ID 會存到 `.env`。`.env` 不會進 git。

## 安裝 vcstage skill

vcstage skill 告訴兩種 Agent 這個專案的規則：先讀 `README.md`、怎麼讀寫資料庫、怎麼新增 Migration（資料表改動檔）。

1. 在這個資料夾打開終端機。
2. 執行：

   ```powershell
   npx skills add mz038197/vanscoding-skills/Teacher/vcstage --agent codex claude-code --copy -y
   ```

這個指令把 skill 複製到 `.agents/skills/vcstage/` 和 `.claude/skills/vcstage/`。它也會寫一個 `skills-lock.json`，記錄裝了哪個 skill。把這兩個資料夾和 `skills-lock.json` 都 commit 到 git。這樣換一台電腦，skill 也在。

Remote Agent 的 skill 由老師裝在平台上。

## 讓 Remote Agent 使用你的電腦（VansPod）

Remote Agent 在平台上執行。它透過 VansPod 讀寫這個資料夾，也透過 VansPod 執行 `uv run --no-sync db`。

1. 打開 VansPod。
2. 把 Project Folder 設成 VCStage 資料夾。
3. 打開 Local Tool Access。
4. 建議打開 Auto Approval。沒有打開時，Remote Agent 每執行一次 `uv run --no-sync db`，你都要按一次核准。
5. 在「Agent 設定」第 3 步授權 MCP 工具。授權時，用和 VansPod 一樣的方式登入：
   - VansPod 用暱稱連線：選暱稱，輸入一模一樣的暱稱，大小寫要相同。
   - VansPod 用 Google 連線：選 Google，用同一個 Google 帳號。

## 內建資料庫

這個專案有一個內建資料庫：`stage/db/app.db`。網頁和 Agent 都把資料存在這裡。你不用寫 SQL，把需求告訴 Agent 就好。

- 網頁用 `stage/db.js` 讀寫資料。舞台第一頁的 notes 清單就是例子。
- Agent 用這個指令讀寫資料：`uv run --no-sync db "SELECT * FROM notes"`。一定要加 `--no-sync`：`uv run app` 執行時，Windows 會鎖住程式檔，沒有 `--no-sync` 可能失敗。
- 資料一改，舞台上的資料會自動更新，不用重新整理。

> 警告：用 `uv run app --host 0.0.0.0` 時，同一個網路的人都能打開你的舞台，也都能改你的資料。只用 `uv run app`，就只有你的電腦能打開。改壞了，用 git 救回 `stage/db/app.db`。

### Migration（資料表改動檔）

Migration 是 `stage/db/migrations/` 裡有編號的 SQL 檔，例如 `001_notes.sql`。每一個 Migration 對資料表做一個改動。全部的 Migration 照編號合起來，就是整個資料庫的資料表。

- 要新增資料表或欄位，Agent 會新增一個 Migration。下一次讀寫資料時，程式自動套用它。
- 網頁和 Agent 執行時只能讀、新增、修改、刪除資料。改資料表的句子（例如 `CREATE`、`ALTER`、`DROP`、`PRAGMA`）會被擋下，訊息是「要改資料表，請新增 Migration」。
- 不要修改已經套用的 Migration。要再改，就新增一個 Migration。
- 兩個 Migration 的編號一樣時，資料庫全部停用，錯誤訊息會說出兩個檔名。把還沒套用的那一個改成下一個編號。

### 外部工具

你可以用外部工具（例如 DB Browser for SQLite）打開 `app.db` 看資料。

- 外部工具裡有還沒儲存的修改時，資料庫會被鎖住。網頁和 Agent 會收到錯誤，請你儲存或關掉外部工具。
- 不要用外部工具改資料表。改資料表要用 Migration。

### 重建資料庫：--reset-db

`app.db` 壞掉時，可以用 Migration 重新建立它。

> 警告：這會清空資料庫裡全部的資料，只留下 Migration 裡的資料。

1. 關掉打開 `app.db` 的外部工具。
2. 在執行 `uv run app` 的終端機按 `Ctrl+C`，結束程式。
3. 執行：

   ```powershell
   uv run app --reset-db
   ```

4. 程式重建資料庫後就結束，不會啟動網頁。執行 `uv run app`，再開始使用。

要救回舊資料，在 commit 之前執行：`git restore stage/db/app.db`（或 `git checkout -- stage/db/app.db`）。

## git 規則

`app.db` 在 git 裡，所以換一台電腦，資料也在。請遵守這些規則：

1. 換電腦前，先 commit 再 push。
2. 開始做之前，先 pull。

git 看不出 `app.db` 裡改了什麼，所以不能合併兩邊的資料。`app.db` 發生衝突時，保留一邊：

- 保留你這台電腦的資料：`git checkout --ours stage/db/app.db`
- 保留另一邊的資料：`git checkout --theirs stage/db/app.db`

然後執行 `git add stage/db/app.db`，再完成 commit。另一邊的資料會不見，所以先想好要保留哪一邊。

## 在左邊選單加一頁

1. 在 `stage/` 裡新增一個 HTML 檔，例如 `stage/about.html`。
2. 在 `stage/pages.json` 加一行：

   ```json
   [
     {"title": "舞台", "file": "index.html", "icon": "home"},
     {"title": "關於", "file": "about.html", "icon": "info"}
   ]
   ```

3. 存檔。左邊選單會自動多出「關於」。

`icon` 是選單上的小圖示，可以不寫。可以用的名稱有：

`home`、`page`、`list`、`check`、`table`、`chart`、`calendar`、`chat`、`user`、`star`、`book`、`image`、`map`、`cart`、`settings`、`info`

沒有寫 `icon`，或寫了不在清單裡的名稱，就用 `page`。

`file` 是 `stage/` 裡的路徑：
- 可以用中文、英文、數字、空格和 `_ - .`。
- 不可以用全形標點（例如 `（）`、`，`）、全形空格和 emoji。
- 用 `/` 分資料夾，例如 `pages/關於.html`。
- 不可以有 `..`，也不可以用 `/` 開頭。

不合規則的那一行不會出現在選單。`pages.json` 格式錯了，選單只會顯示「舞台」。

## 資料夾

```
README.md       你的專案說明（Agent 先讀這個檔）
SETUP.md        這個檔案：範本的設定和使用說明
shell/          後端（殼層）：可以改，改完重新執行 uv run app
stage/          你的區域
  index.html    舞台頁面
  pages.json    左邊選單的頁面清單
  db.js         網頁讀寫資料庫用的程式
  db/app.db     內建資料庫
  db/migrations/  Migration（資料表改動檔）
```

## 給老師

- 第 3 步的清單來自平台（API 文件 Ch.8 `GET /api/v1/identity/oauth/connectable`）。學生帳號只要是這個 Space 的成員就讀得到，不用 Admin。在平台上新增要授權的 MCP 工具或 API 工具，學生按「重新檢查」就會看到。
- 第 3 步會檢查每一項授權還能不能用，原因見老師 repo 裡的 `docs/adr/0003`。MCP 工具用健康檢查（Ch.17）。API 工具會真的呼叫一次「不用輸入的 GET 工具」（Ch.19）。沒有這種工具的 API，只會顯示「已授權過」。
- 第 3 步的「撤銷授權」呼叫平台的 DELETE（MCP 工具用 Ch.9 `/api/v1/identity/mcp/oauth/connections/{mcp_id}`，API 工具用 Ch.8 `/api/v1/identity/oauth/connections/{server_id}`）。學生只能撤銷自己的授權。平台做軟刪除，會留下稽核記錄。
- 對話清單和對話記錄都向平台讀取（API 文件 Ch.15），原因見老師 repo 裡的 `docs/adr/0002`。新對話以學生的第一句話命名。第 4 步測試用的對話，回覆完就會刪掉。
- 內建資料庫的設計見老師 repo 裡的 `docs/adr/0004`。
- 測試：`uv run pytest`。
- 改連接埠：`--port 8800`。不要自動開瀏覽器：`--no-browser`。
- 其他電腦要連進來：`uv run app --host 0.0.0.0`。

  > 警告：用 `--host 0.0.0.0` 時，同一個網路的人都能打開你的舞台，也都能改你的資料。改壞了，用 git 救回 `stage/db/app.db`。

- 模擬模式：不連學校伺服器，用假資料試用介面。登入時什麼都可以填。對話會回固定的文字，並在 notes 資料表新增一筆，讓你看到舞台自動更新。畫面左邊會顯示「模擬模式」。

  ```powershell
  $env:MITAC_MOCK="1"; uv run app
  ```

  模擬模式的程式碼在 `shell/mock.py`，和 `shell/server.py` 裡標了「模擬模式」的幾行。不需要時，可以整段刪掉。
