# 只有這台電腦：共用的檢查

狀態：已同意（VC-370，2026-12-20）。VC-368 用同一套檢查，VC-359 只共用 `Host` 的函式。決定和理由在 `docs/adr/0007-the-account-of-the-student-only-from-this-computer.md`。

VC-369 把右邊畫面的名字從「Agent 設定」改成「連線設定」。第 4 節的入口是 VC-369 以後的。

「這台電腦」是執行 `uv run app` 的電腦。這份文件只寫規則和受保護的入口。

## 1. 規則

受保護的入口，每一項都要通過。任何一項不通過，就不執行，也不碰平台。

1. 連線的來源是 `127.0.0.1` 或 `::1`。
2. `Host` 的名稱是 `127.0.0.1` 或 `localhost`。
3. 有 `Origin` 時，它等於 `http://` 加上 `Host`，連接埠也相同。
4. 有 `Sec-Fetch-Site` 時，它是 `same-origin` 或 `none`。
5. 沒有 `Forwarded`，也沒有 `X-Forwarded-` 開頭的 header。

不通過時回 HTTP 403：

```json
{"error": "只有開這個專案的電腦可以聊天、問 agent 和改設定。如果這就是那台電腦，請改開 http://127.0.0.1:8790/。", "code": "not_this_computer", "url": "http://127.0.0.1:8790/"}
```

`/api/ai/` 下面的入口（ADR 0012），`error` 的第一句是「只有開這個專案的電腦可以用朗讀、語音輸入、即時字幕、即時通話、即時口譯和決策。」其他都一樣。

連接埠用 VCStage 真正在聽的那一個，不用網址列上的。`url` 給右邊的說明用（第 5 節）。

## 2. 三個地方怎麼用

| 檢查 | 聊天和連線設定（VC-370） | 網頁提問（VC-368） | 工具連接埠（VC-359） |
|---|---|---|---|
| `Host` 是這台電腦 | 用共用的函式 | 同左 | 用共用的函式 |
| 來源位址 | 檢查（兩張票同一套） | 同左 | 不另外檢查，因為它只綁定 `127.0.0.1` |
| `Origin` | 有的話要和 `Host` 相同 | 同左 | 有就拒絕，因為網頁不能用工具 |
| `Sec-Fetch-Site` | 檢查 | 同左 | 不檢查，代碼已經夠了 |
| 轉送標記 | 有就拒絕 | 同左 | 不檢查，代碼已經夠了 |
| 代碼 | 不用 | 不用 | 一定要有 `X-VCStage-Code`，不對時回 401 |
| 拒絕時的格式 | `error`、`code` | 同左 | `ok`、`error`、`message`（ADR 0006） |

工具連接埠的行為不因為這份設計改變。

## 3. 程式放在哪裡

- **`Host` 的函式**：`host_names_this_computer(host)`，在 `shell/this_computer.py`。它只看 `Host` 的名稱，不能單獨證明要求來自這台電腦。
- **`shell/this_computer.py`**：由 VC-370 建立，有兩個部分：
  - 一個函式檢查第 1 節的五項，其中 `Host` 用上面的函式。
  - 一個 ASGI middleware 包住 `shell/server.py` 的 app，照第 4 節的清單決定要不要檢查。VC-368 的新入口自動受保護，不用自己再寫。

`shell/this_computer.py` 不可以依賴 `mcp`，因為工具部分啟動失敗時，舞台還是要能開。`shell/tool_port.py` 會 import `mcp`。所以 `Host` 的函式不放在 `shell/tool_port.py`。

### 和 VC-359 整合

VC-359 把 `Host` 的函式從 `Guard` 抽出來，放在 `shell/tool_port.py`。VC-370 把它搬到 `shell/this_computer.py`，`Guard` 從那裡 import 它。

`Origin` 的拒絕和代碼的檢查留在 `Guard`。工具連接埠的行為不變，`tests/test_my_tools_port.py` 也沒有改。

VC-368 只使用 `shell/this_computer.py`，不改它。

## 4. 哪些入口

規則是：全部的入口都受保護，除了開放清單。以後加新的入口，預設就受保護。

**照舊開放**，別台電腦也能用：

| 入口 | 用途 |
|---|---|
| `/`、`/static/…` | 整個畫面的外框 |
| `/stage/…` | 舞台 |
| `POST /api/db/sql` | 舞台用的資料庫（ADR 0004） |
| `POST /api/stage/check`、`GET /api/stage/events` | 舞台自動更新 |

**只接受這台電腦**：

| 功能 | 入口 |
|---|---|
| 狀態 | `GET /api/status`、`GET /api/connection` |
| 登入和登出 | `POST /api/login`、`POST /api/logout` |
| 選 Space、重新建立名單 | `GET /api/spaces`、`POST /api/project-agents/space`、`POST /api/project-agents/rebuild` |
| 授權和撤銷授權 | `GET /api/oauth_links`、`POST /api/oauth_revoke` |
| 對話清單 | `GET /api/sessions`、`POST /api/session/open`、`POST /api/session/new`、`POST /api/session/delete` |
| 聊天和停止 | `POST /api/chat`、`POST /api/chat/stop` |
| 網頁提問（VC-368） | `POST /api/agent/ask` |
| agent 清單（VC-784） | `GET /api/agent/list` |
| 朗讀、語音輸入和決策（ADR 0012） | `POST /api/ai/speak`、`POST /api/ai/listen`、`POST /api/ai/decide` |
| 即時字幕（ADR 0015） | `WebSocket /api/ai/captions` |
| 即時口譯（VC-600） | `WebSocket /api/ai/interpret` |
| 即時通話（ADR 0016） | `WebSocket /api/ai/call` |
| 專案的 agent（VC-369） | `GET /api/project-agents`、`GET /api/project-agents/check`、`POST /api/project-agents/unnamed`、`POST /api/project-agents/needed/close` |
| 聊天對象（VC-369） | `GET /api/chat/partner`、`POST /api/chat/partner`、`GET /api/chat/partner/tools` |
| 「我的工具」畫面的網址（ADR 0009） | `GET /api/my-tools/page` |
| 外觀的設定哪裡不對（ADR 0023）。顏色、字型、字型檔、圓角、名稱和 logo 在 `/static/` 下面，同學也拿得到 | `GET /api/look` |

VCStage 不提供 `/openapi.json`，因為專案用不到它。

## 5. 別台電腦打開時，右邊顯示什麼

右邊只顯示：

> 只有開這個專案的電腦可以聊天。你可以看作品，也可以用舞台上的功能。
>
> 如果這就是那台電腦，請改開 http://127.0.0.1:8790/。

- 不顯示訊息框、對話清單、登入卡片和設定畫面，也不自動打開設定。
- 右上角的連線狀態顯示「不能在這台電腦聊天」。按它沒有作用。這是連線狀態的一個新的值。
- 前端從 `GET /api/status` 的 `not_this_computer` 知道這件事。它和「連不到本機程式」要分開。
- 知道以後，不再每分鐘檢查平台，也不讀對話清單。
- 左邊選單、舞台、資料庫和自動更新照常。使用者還是可以收起右邊。
- 舞台上的按鈕如果會問 agent，就顯示第 1 節的說明。

## 6. `SETUP.md` 的警告

「內建資料庫」和「給老師」的警告各是一小段，指到這一節：

> ## 給同學看你的作品
>
> 執行 `uv run app --host 0.0.0.0`，同一個網路的同學就能打開你的舞台。
>
> - 同學可以：看舞台、使用舞台上的功能，也可以新增、修改和刪除你的資料。
> - 同學不可以：和你的 agent 聊天、看你的對話、從舞台問 agent、用朗讀、語音輸入、即時字幕、即時通話、即時口譯和決策、改連線設定和 agent，或看「我的工具」。
> - 你自己要聊天時，請在這台電腦開 `http://127.0.0.1:8790/`。用平板或別台電腦打開時，也不能聊天。
>
> > 警告：同學改壞資料時，可以用 git 還原，但只救得回 commit 過的資料。做法見「用 git 還原 app.db」。
> >
> > 警告：不要用 ngrok 這類工具把專案放到網際網路上。知道網址的人都能改你的資料。
>
> 只用 `uv run app` 時，只有你的電腦能打開。

## 7. 測試

自動測試走 HTTP 入口。

- 第 1 節的每一項：一個被拒絕，一個相似但通過。
- 走訪 app 的全部路由：不在開放清單的，從別台電腦來都回 403。這樣以後漏掉的入口，測試會失敗。
- 開放清單的入口，從別台電腦來照常能用。
- 被拒絕的要求沒有副作用：登入、Email、名單和目前的對話都不變，也沒有呼叫平台。
- FastAPI 的 `TestClient` 預設的 `Host` 和來源不是這台電腦。受保護入口的測試用 `tests/clients.py` 的 `this_computer()`，它用 `http://127.0.0.1:8790` 和來源 `127.0.0.1`。

實際執行時要看，都用模擬模式和假資料，不用登入平台：

| 編號 | 要測什麼 | 預期 |
|---|---|---|
| A | 這台電腦用 `127.0.0.1` 和 `localhost` 各開一次，把登入、選 Space、聊天、停止、刪除對話、授權和登出都做一遍 | 全部照舊 |
| B | `--host 0.0.0.0`，從另一台電腦或手機打開 | 看得到舞台，可以登記資料，舞台會自動更新。右邊是第 5 節的畫面 |
| C | 同一台電腦開自己的區網位址 | 和 B 相同，並說明要改開哪個網址 |
| D | 經過轉送工具打開。要先得到同意，因為網址會公開 | 右邊是第 5 節的畫面 |
| E | Chrome、Edge 和 Firefox 各做一次 A | 瀏覽器自己加的 header 不會擋到這台電腦 |
