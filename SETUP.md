# VCStage 設定和使用說明

VCStage 學生專案範本。`README.md` 是你自己專案的說明，這個檔案是範本的設定和使用說明。

這是一個在你自己電腦上執行的網頁程式。

- 左邊：選單。之後放你專案的頁面。下面的「我的工具」顯示你自己的 Python 工具。
- 中間：舞台。它顯示選單上選的頁面，第一頁是 `stage/index.html`。之後你會用 Coding Agent，把舞台改成你自己的專案。
- 右邊：和你的 agent 對話。它在 Agent Builder（神通）平台上執行，或用 PEAS 在你的電腦執行。連線設定也在這裡：按對話框右上角的狀態按鈕。

你讓 agent 用改檔案的工具時，它可以修改 `stage/` 裡的檔案。檔案一改，舞台會自動重新載入。

你的專案可以用好幾個 agent。右邊一次和一個聊，最上面的「和誰聊」寫著現在是誰。按那個名字就可以換人。它正在回答時不能換：等它說完，或先按「停止」。換人只影響右邊，不會改到網頁用的 agent。

用 Agent Builder 時，對話存在平台上。用 PEAS 時，對話只存在這台電腦。對話框上方的清單只列出你和現在這個 agent 的對話。換人以後，會打開你和那個 agent 最新的對話。從網頁問 agent 時，清單不會多出東西。你可以：

- 選一個舊的對話，就可以接著聊。Agent 記得那個對話前面的內容。
- 「+ 新對話」：開始新的對話。第一句話會變成這個對話的名稱。
- 「刪除」：刪掉目前的對話，刪了就救不回來。要連按兩次才會刪。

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

3. 第一次打開時，右邊會自動顯示「連線設定」。完成 4 個步驟：
   1. 選 agent 來源。老師沒有說時，用 Agent Builder，再登入（Base URL、Email、密碼）。老師說用 PEAS 時，照「選 agent 來源」做，不用登入。
   2. 選一個 Space，再按「＋ 建立 agent」做一個 agent，或在清單裡按一個 agent 的「和它聊」。做法見「建立和使用 agent」。
   3. 授權 MCP 工具和 API 工具：按每一個「連結」，在打開的頁面登入。回到 VCStage 時，它會自動檢查。滑鼠移到燈上，會顯示它的意思：
      - 綠燈：可以用。
      - 紅燈，旁邊有「連結」：授權失效了，再按一次「連結」。
      - 紅燈，旁邊寫「無法使用」：通常是工具的伺服器有問題，請問老師。
      - 灰燈，旁邊有「連結」：還沒連結，按「連結」。
      - 灰燈，旁邊有「撤銷」：VCStage 沒辦法檢查，可以繼續。如果 agent 用不了這個工具，先撤銷，再按「連結」。

      要換一個帳號時，先按「撤銷」，再按「確定撤銷？」，然後按「連結」。如果 agent 的視窗寫著「還沒接上工具」，授權完再按視窗裡的「接上工具」。
   4. 送出測試訊息，看到 agent 的回覆就完成了。問的是右邊「和誰聊」的那一個。

密碼只放在程式的記憶體裡，不會存檔。程式重新啟動後，右邊的對話框會請你再輸入一次密碼。
Base URL 和 Email 會存到 `.env`。`.env` 不會進 git。
Space 和 agent 名單會存到 `agents.json`。這個專案做的 agent 寫在 `agents/`。請把這兩個都 commit 進 git，換電腦時 agent 也在。VCStage 不會把 Email 和密碼寫進去。

## 選 agent 來源：Agent Builder 或 PEAS

agent 來源就是 agent 在哪裡執行。整個專案用同一種，在「連線設定」第 1 步選。沒有選過時是 Agent Builder。老師沒有說要換，就不用換。

| | Agent Builder | PEAS |
|---|---|---|
| 在哪裡執行 | 學校的平台 | 你的電腦 |
| 要準備什麼 | 帳號和密碼，有時要先開 VPN | 老師這次上課的邀請碼 |
| 什麼時候能用 | 平台連得到的時候 | 只有上課的時候 |
| 對話存在哪裡 | 平台 | 只在這台電腦 |
| 和隊友 | 可以共用同一個 agent | 每個人用自己電腦上的 agent |

- 第一次選 PEAS 時，VCStage 會下載需要的套件。要有網路，可能要等幾分鐘。裝好才會換過去。失敗時，按「再試一次」。
- 換來源不會刪掉東西。換回來時，原來的 agent 和對話都還在。對話不會搬到另一種來源。
- PEAS 只能用 `agents/` 裡有 Agent 設定的 agent。換過去以前，VCStage 會列出不能用的 agent 和用到它們的網頁，讓你決定。
- 你的選擇存在 `agent-source.json`，會進 git。所以組員拿到專案時，也用同一種來源，但是每台電腦要自己按「安裝 PEAS」和「連結」。

這份說明寫到登入 Agent Builder、Space、平台和 VansPod 的地方，用 PEAS 時都不用做。

### 連結和撤銷（PEAS）

1. 在「連線設定」第 3 步，按 vans-mcp 旁邊的「連結」。
2. 在瀏覽器打開的頁面，輸入老師的邀請碼，再同意。你在那個網頁已經登入，而且在這堂課裡時，可能只要同意。
3. 回到 VCStage，看到綠燈就完成了。沒做完就關掉頁面時，再按一次「連結」。

連結以後，VCStage 會拿到這次上課的課堂金鑰。你不用複製它，畫面也不會顯示它。PEAS 的 agent 只用連結拿到的金鑰，不用 `.env` 裡的。

- **下課後**：課堂金鑰會失效，PEAS 的 agent 就不能回答。回家也不能用。agent 和對話都還在，下次上課再按一次「連結」。
- **撤銷**：按「撤銷」，再按「確定撤銷？」，會刪掉這台電腦上的金鑰。金鑰本身最晚到下課才會失效。用別人的電腦時，離開前請先撤銷。

### 三組工具

按 agent 的名字，在視窗的右邊勾工具，再按「儲存」。新的 agent 只打開「我的工具」。

- **我的工具**：你在 `tools/` 做的工具，全部一起打開或關掉。不用打開 VansPod。
- **這台電腦**：「讀寫檔案」只能用這個專案裡的檔案，也不能打開放密鑰的檔案，例如 `.env`。「執行指令」沒有這些限制。
- **vans-mcp**：上網搜尋、產生圖片、日曆、寄信、待辦事項和 Discord 等，一個一個勾。Google 和 Discord 要另外連結：agent 第一次用到時，聊天的畫面會給你連結的網址。產生的圖片存在 `stage/images/`。

> 警告：勾了以後，agent 會直接用，不會先問你。信寄出去就收不回來。
>
> 警告：「執行指令」可能會刪掉專案外的檔案，也讀得到 `.env`。「讀寫檔案」可以改你的程式和設定。網頁、檔案或別人的訊息裡的文字，也可能讓 agent 這樣做。在自己的電腦上，要由你自己承擔。

用「這台電腦」以前，你要先看警告，再勾「我看過了，我同意」。每台電腦、每個 agent 都要同意一次。請自己看、自己勾，不要請 Coding Agent 代替你。

### PEAS 的模型、對話和刪除

- **模型**：在 agent 的視窗選。老師設「自動」時，只有「自動」。老師開放幾個模型時，可以選一個。你選的模型這堂課沒開放時，VCStage 會請你重選。
- **改 agent**：按「儲存」以後，下一則訊息就用新的設定，不用送出。
- **對話**：只存在這台電腦的 `.vcstage/`，不進 git。換電腦就看不到。學校的電腦還原以後，對話也會不見。
- **老師可能看得到**：老師開了對話紀錄時，可能看得到你們的對話，還有 agent 讀過的檔案內容和指令結果。
- **做到一半停下來**：一則回答最多用 10 輪工具。要它接著做時，說「繼續」。
- **刪除**：會刪掉 Agent 設定，和這台電腦上和它的對話。這個 agent 在 Agent Builder 也有時，要先換回 Agent Builder 才能刪。

## 建立和使用 agent

下面寫的是 Agent Builder。選 PEAS 時畫面差不多，不一樣的地方在「選 agent 來源」。

都在「連線設定」第 2 步。按對話框右上角的狀態按鈕，隨時可以回來。

先選一個 Space。一個專案只用一個 Space。下面的「Agent 設定」是一個清單，列出這個 Space 裡你看得到的全部 agent，不管是在哪裡做的。

每個 agent 一列，有燈、名字、用在幾頁和一個按鈕。滑鼠移到燈上，會顯示它的意思：

- 綠燈，「正常」：可以聊天。按「和它聊」。
- 紅燈，「失敗」：有東西要修。只有紅燈會慢慢變亮變暗。按「查看」，看原因和怎麼修。
- 灰燈，「還沒好」：它沒有壞，只差一步。按「查看」，做完那一步。
- 沒有燈：現在讀不到它的狀態。

按 agent 的名字，會打開它的視窗。左邊是用途、狀態和用在哪幾頁，右邊是模型和工具。打開視窗時，VCStage 才檢查它能不能聊天，所以綠燈可能會變成紅燈。

- 不用自己選網頁要用誰：網頁寫了誰的名字，就是在用誰。網頁有沒有用它，不會改變它在清單的位置。
- 專案需要、但是這個 Space 裡沒有的，排在最前面。例如還沒建立的 agent。
- 按標題「Agent 設定」可以收起清單。收起來時，標題還是會寫有幾個 agent，和幾個失敗。
- 有 9 個以上的 agent 時，可以用名字、用途或編號找。

### 做一個新的 agent

有兩種做法：

- **自己做**：按「＋ 建立 agent」，填名字、用途、個性和工具，再按「建立」。做好就可以在右邊和它聊。
- **請 Coding Agent 做**：告訴它你想要什麼，例如「我的點心店想要一個海盜店長，會跟客人聊天」。它會先問你，要用 Space 裡現成的，還是做一個新的。

工具先選「我的工具」就好，agent 會用你在 `tools/` 裡的工具。這裡選的是第一次接上的工具。以後要換，看下面的「換工具和模型」。

> 警告：選「vans-mcp 全部」時，agent 也可以用日曆、寄信和傳 Discord 訊息，VansPod 都不會跳出來問你。確定需要再選。

### 換工具和模型

按 agent 的名字，在視窗的右邊改，再按「儲存」。別的地方做的 agent 也可以這樣改。

- **工具**：每個 MCP 工具是一組，裡面的工具一個一個勾。寫著「請先做第 3 步授權」時，按「去第 3 步」。
- **模型**：選「用 Space 的預設」，或選一個 provider，再選它的模型。provider 是提供模型的服務，由老師加到 Space。讀不到有哪些模型時，自己打模型的名字。

> 警告：vans-mcp 的日曆、寄信和 Discord 工具，不會先問你。確定需要再勾。

- 你打開視窗以後，有人改了同一個 agent 的工具或模型時，VCStage 不會直接儲存。它會列出兩種，讓你選。
- 換了以後 agent 不能聊天時，VCStage 會試著放回原來的設定，並告訴你結果。
- 有些 agent 由幾個 agent 組成。視窗的右邊會列出裡面的 agent，按名字就會打開那一個，再換它的工具和模型。
- 工具和模型只存在 Agent Builder，不在專案的檔案裡。所以「修改個性」和 Coding Agent 更新 agent 時，都不會改到你勾的工具和選的模型。

### 修改和刪除

按 agent 的名字，按鈕在視窗的左邊：

- **修改**：按「修改個性」，可以改名字、用途和個性，改完按「儲存」。Agent Builder 上的也會一起更新。如果它還是照舊的說，請按「新對話」。
- **改名**：改名以後，如果還有網頁寫著舊名字，它的視窗會告訴你。按「複製給 Coding Agent 的話」，貼給 Coding Agent，請它一起改。
- **刪除**：按「刪除」，再到下一個視窗裡確認。別的專案也可能在用它，但是 VCStage 看不到。

> 警告：刪除會把 agent 從 Agent Builder 刪掉，刪了就救不回來，和它的對話也可能不見。`agents/` 裡的 Agent 設定會留著，以後可以再建一個新的。

只有這個專案做的 agent，可以在這裡改名字、用途和個性，也可以刪除。別的地方做的，這裡可以換工具和模型，其他的請到 Agent Builder 改。

### 和 agent 聊，讓網頁用它

- **和它聊**：按綠燈那一列的「和它聊」，右邊就換成和它聊。它還沒準備好時是灰燈：按「查看」，再按「準備好」。
- **讓網頁用它**：按 agent 的名字，再按視窗裡的「讓網頁用它」。VCStage 會複製一句話。把它貼給 Coding Agent，Coding Agent 會問你要放在哪一頁。

### 有問題時

- **紅燈或灰燈**：按「查看」，看視窗裡的說明，再按說明下面的按鈕。例如「平台上找不到」時，可以按「重新建立」或「換一個 agent」。
- **「它用的 provider 不在這個 Space 了」**：按「選別的 provider」，選好 provider 和模型，再按「儲存」。
- **清單沒有燈，上面寫「現在讀不到」**：平台沒有回答。按「再試一次」。
- **Coding Agent 請你到 VCStage 選**：VCStage 會打開一個視窗。看完再按，按好以後告訴 Coding Agent。
- **VCStage 說「已經有人建好了」**：這台電腦第一次修改、更新或刪除別人建的 agent 時會問。同一組一起用的，選「和組員用同一個」：你改了，組員的也會跟著變。老師發的範例或別組的專案，選「建立自己的」。只換工具或模型時不會問，會直接改那一個 agent。
- **用別人的專案，但是你的帳號不能用那個 Space**：選自己的 Space，再按「換過去」。這個專案的 agent 要重新接上，或重新建立。重新建立的 agent，工具和模型要再選一次。
- **`agents.json` 壞掉**：對話和網頁問 agent 都會停用，舞台和資料照常能用。修好檔案後按「重新讀取」。也可以按「重新建立名單」，選 Space，再按「重新建立」。壞的檔案會改名成 `agents.json.bak` 留著。已經有這個檔案時，名字後面會加編號。別的地方做的 agent 要重新接上。
- **`agents.json` 或 `agents/` 裡的 `.record.json` 有 git 合併衝突**：請 Coding Agent 問你要哪一個版本，再整份用那一個，不要兩份混在一起。

舊專案的 `.env` 裡有 Space 和 agent，而且還沒有 `agents.json` 時，照常能用。你第一次建立 agent、接上 agent 或選 Space 時，VCStage 會把原來的 agent 放進 `agents.json`。以後就只看 `agents.json`。

## 讓網頁問 agent

左邊選單的「問 agent 範例」是一間小點心店：算總價用一般程式，按「請店長推薦」才問 agent。想在自己的網頁問 agent 時，請 Coding Agent 照 `stage/agent-example.html` 做。Coding Agent 會在網頁寫明要問哪一個 agent。

- 使用者按了按鈕才問。一次只能問一個，最多等 3 分鐘。
- 離開或重新整理網頁時，提問就停止。agent 可能已經做了一部分。
- 用 PEAS 時，網頁問的 agent 不能用「這台電腦」的工具，勾了也一樣。
- agent 不記得上一次的問題，也看不到網頁。需要的資料要寫在問題裡。
- 問不到 agent 時，網頁通常只會說「請看右邊的說明」。右邊會寫原因和下一步。弄好以後，回到網頁再按一次。
- 用 PEAS 時，如果還沒有安裝 PEAS、還沒有連結，或課堂金鑰失效了，原因和下一步會直接寫在網頁上。
- 舊的網頁可能沒有寫要問誰。「連線設定」第 2 步會列出這些網頁。按「選一個」或「改問別人」，決定它們要問誰。用 PEAS 時不能這樣選。那時網頁沒有寫要問誰，會有這些情況：
  - 以前在 Agent Builder 選好的 agent，用 PEAS 也可以用：它直接回答，右邊沒有提示。
  - 以前在 Agent Builder 選好的 agent，專案裡沒有它的 Agent 設定：右邊會寫「這個網頁需要…」和它的名字。按「自己建立」，建立一個同名的 agent。也可以按「打開「連線設定」」，在第 1 步換回 Agent Builder。
  - 以前在 Agent Builder 選好的 agent，它的 Agent 設定寫錯了：右邊會寫「這個網頁需要…」和它的名字，也會寫出它寫錯了什麼。請 Coding Agent 修好它。
  - 以前沒有選過，專案有可以用的 agent：右邊會給你一句話。把它貼給 Coding Agent，請它在網頁寫上名字。
  - 以前沒有選過，專案也沒有可以用的 agent：右邊只有「＋ 建立 agent」這個按鈕。

## 讓網頁朗讀、語音輸入和決策

你的網頁可以用三種 AI 功能。對 Coding Agent 說你想要的，例如：

- **朗讀**：網頁用 AI 語音念出文字。「按一下就念出景點介紹」
- **語音輸入**：使用者說話，網頁拿到文字。「點心訂單可以用說的」
- **決策**：網頁馬上做一個小判斷。「有人留言，馬上分成問題、稱讚或抱怨」

三種都要用課堂金鑰。用 PEAS 時，在「連線設定」第 3 步按「連結」就好，不用貼金鑰。用 Agent Builder 時，第一次使用和每次上課，都照這樣做：

1. 打開 <https://ai.vanscoding.com/portal>，輸入老師這次上課的邀請碼，按「複製 API Key」。
2. 打開專案的 `.env`，找到 `VCR_API_KEY=` 這一行。`=` 後面有舊的金鑰時，先刪掉，再貼上新的，然後存檔。沒有這一行時，重新執行 `uv run app`，VCStage 會加上。
3. 回到網頁再按一次。不用重開 VCStage。

- 下課後，課堂金鑰會失效，這三種功能也會停。網頁的其他功能照常。下次上課再連結一次，或換新的金鑰，就又能用。
- 不能用時，網頁會寫出原因和下一步。
- 老師選「學生自選」模型時，朗讀只能用一個 Google 的模型。老師沒有開放它，朗讀就不能用。
- AI 會判斷錯。所以 Coding Agent 只把決策的結果記在剛新增的那一筆，不會讓網頁照結果自動刪除或隱藏資料。

> 警告：課堂金鑰只貼在 `.env`。不要貼到網頁程式或聊天裡，別人會拿去用。

## vcstage skill（已內建，不用另外裝）

vcstage skill 告訴兩種 Agent 這個專案的規則：先讀 `README.md`、怎麼讀寫資料庫、怎麼新增 Migration（資料表改動檔）。

這個專案已經有 vcstage skill，不用另外安裝。它在 `.agents/skills/vcstage/`。不要刪掉這個資料夾，也不要改裡面的檔案：更新 VCStage 時，它一律換成新版，你的修改會不見。

想用它時，對 Coding Agent 說「用 vcstage skill 幫我做一個工具：…」。Coding Agent 說找不到這個 skill 時，請它讀 `.agents/skills/vcstage/SKILL.md`。

你可以改專案的做法，例如把資料改存 Google 試算表。Agent 會在 `README.md` 的「和範本不一樣的地方」記一句，之後的 Agent 就照 README 做。保護你的規則不會因此取消，例如刪除資料前先問你。

Remote Agent 的 skill 由老師裝在平台上。

## 請 Coding Agent 畫圖

對 Coding Agent 說你想要的圖，例如「幫我畫一張海盜店長，放在首頁」。它會產生圖片，存進專案，再放進網頁。

- 第一次使用時，瀏覽器會打開登入畫面。輸入老師給你的邀請碼。
- 圖片只在課程進行中可以產生。已經存進專案的圖片，課程結束後還在。
- VS Code 問你信不信任這個資料夾時，選信任。不信任時，Coding Agent 不能用這個工具。

## 更新 VCStage，或恢復原本的

對 Coding Agent 說其中一句：

- 「幫我更新 VCStage」：拿到老師修好和新加的東西。你改過的地方會留著，或和新版合起來。不能兩個都要時，Coding Agent 會先問你。只有 vcstage skill 一律換成新版。
- 「VCStage 壞了，幫我恢復原本的」：把 VCStage 的程式換回你這一版的原版。你在這些檔案裡的修改會不見，所以 Coding Agent 會先告訴你是哪些，你同意才換。

兩種都不會改你的網頁、工具、agent、agent 來源、`.env` 和資料庫。更新以後，PEAS 可能要再安裝一次，第 1 步會告訴你。Coding Agent 會先請你關掉 VCStage，再把你現在的東西 commit。做完以後不會自動 push，要自己 push。

Coding Agent 說不知道怎麼做時，貼這一句：

> 幫我更新 VCStage：先把 https://github.com/mz038197/vcstage-template 完整 clone 到專案外面的新暫存資料夾，再讀裡面的 `.agents/skills/vcstage/references/update-vcstage.md`，照它的步驟更新我現在這個專案。

要恢復時，把「幫我更新 VCStage」改成「VCStage 壞了，幫我恢復原本的」，把最後的「更新」改成「恢復」。

## 讓 Remote Agent 使用你的電腦（VansPod）

這一節只給 Agent Builder。用 PEAS 時不用 VansPod。

Remote Agent 在平台上執行。它透過 VansPod 讀寫這個資料夾，也透過 VansPod 執行 `uv run --no-sync db`。

1. 打開 VansPod。
2. 把 Project Folder 設成 VCStage 資料夾。
3. 打開 Local Tool Access。
4. 建議打開 Auto Approval。沒有打開時，Remote Agent 每執行一次 `uv run --no-sync db`，你都要按一次核准。
5. 在「連線設定」第 3 步授權 MCP 工具。授權時，用和 VansPod 一樣的方式登入：
   - VansPod 用暱稱連線：選暱稱，輸入一模一樣的暱稱，大小寫要相同。
   - VansPod 用 Google 連線：選 Google，用同一個 Google 帳號。

## 我的工具

「我的工具」是你自己的 Python 工具，放在 `tools/`。一個工具就是一個 Python 函式。

按左邊選單的「我的工具」，中間就會顯示：

- 左欄是 agent 看到的：中文名稱、英文名字、用途和要填的值。
- 右欄是完整的 Python 程式和行號。

檔案一改，這個畫面會自己更新。工具不能用時，畫面會寫出第幾行和原因。按「複製給 Coding Agent」，再貼給 Coding Agent，請它修好。

想要新工具時，對 Coding Agent 說：「用 vcstage skill 幫我做一個工具：（想讓工具做的事）」。

只有執行 `uv run app` 的電腦看得到「我的工具」。別台電腦的選單沒有它。

## 內建資料庫

這個專案有一個內建資料庫：`stage/db/app.db`。網頁和 Agent 都把資料存在這裡。你不用寫 SQL，把需求告訴 Agent 就好。

- 網頁用 `stage/db.js` 讀寫資料。舞台第一頁的 notes 清單就是例子。
- Agent 用這個指令讀寫資料：`uv run --no-sync db "SELECT * FROM notes"`。一定要加 `--no-sync`：`uv run app` 執行時，Windows 會鎖住程式檔，沒有 `--no-sync` 可能失敗。
- 資料一改，舞台上的資料會自動更新，不用重新整理。

> 警告：用 `uv run app --host 0.0.0.0` 時，同一個網路的人都能改你的資料。先看「給同學看你的作品」。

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

> 警告：這會清空資料庫裡全部的資料，只留下 Migration 裡的資料。git 只找得回 commit 過的資料，上一次 commit 以後新增或修改的資料會不見。例如早上 commit，下午收 20 筆訂單再重建，那 20 筆就找不回來。

1. 關掉打開 `app.db` 的外部工具。
2. 在執行 `uv run app` 的終端機按 `Ctrl+C`，結束程式。
3. 把 `stage/db/` 整個資料夾複製到專案資料夾外面。
4. 執行：

   ```powershell
   uv run app --reset-db
   ```

5. 程式重建資料庫後就結束，不會啟動網頁。執行 `uv run app`，再開始使用。

要拿回重建前的資料，先結束程式，再選一種：

- 用第 3 步的複本：刪掉 `stage/db/`，再把複本整個資料夾放回來。資料和重建前一樣。
- 用 git：在下一次 commit 之前，照下面的「用 git 還原 app.db」做。只會回到上一次 commit。

### 用 git 還原 app.db

> 警告：git 只找得回 commit 過的資料。還原後，上一次 commit 以後新增或修改的資料會不見。

程式寫到一半當掉時，`stage/db/` 會留下暫存檔 `app.db-journal`。它還在時，不要直接用 git 還原，資料庫會壞掉。照這個順序做：

1. 關掉打開 `app.db` 的外部工具。在執行 `uv run app` 的終端機按 `Ctrl+C`，結束程式。
2. 把 `stage/db/` 整個資料夾複製到專案資料夾外面。
3. 執行 `uv run --no-sync db "SELECT 1"`。資料庫會自己復原寫到一半的資料，並刪除暫存檔。如果它說 `app.db` 壞了，繼續做第 4 步。如果是其他的錯誤，照訊息修好，再做一次這一步。如果它成功，先執行 `uv run app` 看看資料。資料正常，就不用還原。
4. 還是要還原時，先結束程式，再看 `stage/db/` 裡有沒有 `app.db-journal`。如果還有，刪掉它，並馬上做第 5 步。只刪暫存檔、不還原，資料庫也會壞掉。
5. 執行 `git checkout HEAD -- stage/db/app.db`。

## 給同學看你的作品

執行 `uv run app --host 0.0.0.0`，同一個網路的同學就能打開你的舞台。

- 同學可以：看舞台和 `stage/images/` 裡的圖片、使用舞台上的功能，也可以新增、修改和刪除你的資料。
- 同學不可以：和你的 agent 聊天、看你的對話、從舞台問 agent、用朗讀、語音輸入和決策、改連線設定和 agent，或看「我的工具」。
- 你自己要聊天時，請在這台電腦開 `http://127.0.0.1:8790/`。用平板或別台電腦打開時，也不能聊天。

> 警告：同學改壞資料時，可以用 git 還原，但只救得回 commit 過的資料。做法見「用 git 還原 app.db」。
>
> 警告：不要用 ngrok 這類工具把專案放到網際網路上。知道網址的人都能改你的資料。

只用 `uv run app` 時，只有你的電腦能打開。

## git 規則

`app.db` 在 git 裡，所以換一台電腦，資料也在。請遵守這些規則：

1. 換電腦前，先 commit 再 push。
2. 開始做之前，先 pull。

git 看不出 `app.db` 裡改了什麼，所以不能合併兩邊的資料。`app.db` 發生衝突時，只能保留一邊：

1. 先想好要保留哪一邊。另一邊的資料會不見。
2. 關掉打開 `app.db` 的外部工具，再結束程式。
3. 把 `stage/db/` 整個資料夾複製到專案資料夾外面。
4. 看 `stage/db/` 裡有沒有暫存檔 `app.db-journal`。如果有，刪掉它，並馬上做第 5 步。
5. 執行其中一個指令：
   - 保留你這台電腦的資料：`git checkout --ours stage/db/app.db`
   - 保留另一邊的資料：`git checkout --theirs stage/db/app.db`
6. 執行 `git add stage/db/app.db`，再完成 commit。

## 在左邊選單加一頁

1. 在 `stage/` 裡新增一個 HTML 檔，例如 `stage/about.html`。
2. 在 `stage/pages.json` 加一行：

   ```json
   [
     {"title": "舞台", "file": "index.html", "icon": "home"},
     {"title": "問 agent 範例", "file": "agent-example.html", "icon": "chat"},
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
AGENTS.md       給 Coding Agent 的說明：請它先讀 vcstage skill。可以加你自己的規則，更新和恢復都不會改它
agents.json     agent 名單：在「連線設定」第 2 步選好 Space 後才有，只由 VCStage 寫
agent-source.json  agent 來源：在第 1 步選過才有，只由 VCStage 寫
agents/         這個專案做的 agent：一個 .md 檔案一個，說明在 agents/README.md
.vcstage/       這台電腦自己的東西，不進 git：PEAS 的對話、套件和金鑰。不要改，也不要傳給別人
shell/          後端（殼層）：可以改，改完重新執行 uv run app
  agent_list.py             讀寫和檢查 agent 名單
  agent.py                  Coding Agent 建立、更新和接上 agent 的指令
  page_question.py          網頁問 agent 的流程
  page_question_cleanup.py  登入後，清掉網頁問 agent 留下來的臨時 Session
  my_tools_page.py          「我的工具」畫面的連接埠
  stage_version.py          網頁問 agent 時，決定舞台什麼時候重新載入
tools/          我的工具：一個檔案一個工具，說明在 tools/README.md
stage/          你的區域
  index.html    舞台頁面
  agent-example.html  「問 agent 範例」頁
  pages.json    左邊選單的頁面清單
  agent.js      網頁問 agent 用的程式
  ai.js         網頁朗讀、語音輸入和決策用的程式
  db.js         網頁讀寫資料庫用的程式
  db/app.db     內建資料庫
  db/migrations/  Migration（資料表改動檔）
```

## 給老師

- agent 來源的設計見老師 repo 裡的 `docs/adr/0014`。你不能從遠端換來源，要請學生在第 1 步選。
- PEAS 的模型由你的 router 付費。學生看到的模型照這堂課的設定。設「學生自選」但是沒有開放模型時，agent 不能回答。
- 第 3 步的清單來自平台（API 文件 Ch.8 `GET /api/v1/identity/oauth/connectable`）。學生帳號只要是這個 Space 的成員就讀得到，不用 Admin。在平台上新增要授權的 MCP 工具或 API 工具，學生重新打開「連線設定」就會看到。「連線設定」已經打開時，離開 VCStage 的分頁再回來也可以。
- 第 3 步會檢查每一項授權還能不能用，原因見老師 repo 裡的 `docs/adr/0003`。MCP 工具用健康檢查（Ch.17）。API 工具會真的呼叫一次「不用輸入的 GET 工具」（Ch.19）。沒有這種工具的 API，連結以後只會顯示灰燈和「撤銷」。
- 第 3 步的「撤銷」和紅燈旁邊的「連結」呼叫平台的 DELETE（MCP 工具用 Ch.9 `/api/v1/identity/mcp/oauth/connections/{mcp_id}`，API 工具用 Ch.8 `/api/v1/identity/oauth/connections/{server_id}`）。學生只能撤銷自己的授權。平台做軟刪除，會留下稽核記錄。
- 對話清單和對話記錄都向平台讀取（API 文件 Ch.15），原因見老師 repo 裡的 `docs/adr/0002`。新對話以學生的第一句話命名。第 4 步測試用的對話，回覆完就會刪掉。
- 每個新的 Space 要先加 provider，再設預設模型（API 文件 Ch.13、Ch.10）。沒有做時，學生不能建立 agent，會看到「這個 Space 還沒有設定模型，請告訴老師」。
- 換了 Space 的預設模型，從專案做的 agent 會一起換。學生在 agent 的視窗或平台選過模型的不會換。平台要求寫明模型時，VCStage 會寫入當時的預設，並在建立時告訴學生，這種也不會換。
- 學生在 agent 的視窗勾的工具和選的模型，只存在平台上，不在 git 裡。在別的 Space 重新建立時，agent 只有 Agent 設定那一行寫的工具，和那個 Space 的預設模型。學生要在視窗裡再選一次。在同一個 Space「重新建立」，或選「建立自己的」時也一樣。
- 學生只能選 Space 已經有的 provider，不能新增，也不用填網址或金鑰。文件寫，讀 provider 要 Space 的 Admin（API 文件 Ch.13）。學生的帳號能不能讀，在真的平台還沒確認。讀不到時，視窗會寫「現在讀不到這個 Space 有哪些 provider」，學生仍然可以勾工具。
- 你在平台刪掉一個 provider 時，自己選了它的 agent 會變成紅燈。學生的帳號讀不到 provider 時，清單不會因此變紅，但是打開視窗的健康檢查仍然可能讓它變紅。學生要在視窗裡選別的。專案沒有用到的 agent，學生打開它的視窗以後才會變紅。
- 平台讓學生的帳號改 agent 時，學生可以換 Space 裡每一個 `llm` agent 的工具和模型，包括別組和你做的。VCStage 不會先提醒。
- 學生的帳號要能在 Space 裡列出和建立 agent。不能建立或更新時，學生會看到「你的帳號現在不能建立或更新 agent，請告訴老師」。
- Space 裡要有 vans-mcp，agent 才接得上工具。沒有時，agent 只能聊天。
- 發範例專案時，如果學生和你用同一個 Space，學生第一次修改裡面的 agent，會看到「已經有人建好了」的視窗。請學生選「建立自己的」。選「和組員用同一個」會改到你的 agent。只換工具或模型時不會出現這個視窗，所以會直接改到你的 agent。
- 有些 agent 還不能聊天，因為平台上沒有它的 App。學生要用時，VCStage 會先問學生，再建一個 App。它的說明是「VCStage 為 <agent 的平台名字> 準備的」。沒有人用時不會自動刪掉，你可以在平台刪。
- 在專案裡做 agent 的設計見老師 repo 裡的 `docs/adr/0010`。一個清單，和在視窗裡換工具和模型的設計，見 `docs/adr/0013`。
- 內建資料庫的設計見老師 repo 裡的 `docs/adr/0004`。
- 測試：`uv run pytest`。
- 改連接埠：`--port 8800`。不要自動開瀏覽器：`--no-browser`。
- 其他電腦要連進來：`uv run app --host 0.0.0.0`。

  > 警告：同一個網路的人都能改你的資料，但是不能聊天。先看「給同學看你的作品」。

- 模擬模式：不連學校伺服器，用假資料試用介面。登入時什麼都可以填。對話會回固定的文字，並在 notes 資料表新增一筆，讓你看到舞台自動更新。畫面左邊會顯示「模擬模式」。你也可以試「＋ 建立 agent」，和在視窗裡換工具和模型：agent 是假的，`.env`、`agents.json` 和 `agents/` 都不會變。重新啟動後，就回到原來的樣子。

  ```powershell
  $env:MITAC_MOCK="1"; uv run app
  ```

  要看平時少見的畫面時，再加上 `$env:MITAC_MOCK_CASE="many"`。`many` 是 Space 裡有 60 個 agent。其他的寫在 `shell/mock.py` 的最上面。

  模擬模式的程式碼在 `shell/mock.py`，和 `shell/server.py` 裡標了「模擬模式」的幾行。不需要時，可以整段刪掉。
