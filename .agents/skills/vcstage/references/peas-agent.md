# agent 來源是 PEAS 時：做和改 agent

這一份給 Coding Agent。agent 來源記在專案根目錄的 `agent-source.json`：`{"source": "peas"}` 是 PEAS，沒有這個檔案就是 Agent Builder。它由學生在「連線設定」第 1 步選，你只讀它。

PEAS agent 在學生的電腦執行，不用登入，也沒有 Space。它需要學生在第 1 步裝好 PEAS，並在每次上課時，到第 3 步按「連結」。下課後它不能回答，這不是程式壞了。

## 指令的回答

指令和結束代碼和 `references/make-agent.md` 的表相同。VCStage 要開著，不用登入。回答不同：

| 指令 | PEAS 的回答 |
|---|---|
| `status [檔名]` | 有 `"source": "peas"`。列出 `agents/` 裡的 agent、狀態和用在哪幾頁。`other_pages` 和 `logged_in` 是 `null`。還沒有安裝 PEAS，或沒有可以用的連結時，`message` 寫原因和下一步 |
| `send <檔名>` | 不送出任何東西，只檢查檔案能不能用。可以用時 `result` 是 `unchanged`，寫錯時 `code` 是 `file_broken`。還沒有安裝 PEAS 時不檢查檔案，`code` 是 `source_closed` |
| `delete <檔名>` | 打開刪除的視窗，由學生決定 |
| `list`、`use` | 不能用，`code` 是 `only_agent_builder` |

- `send` 不檢查連結，所以它說可以用時，agent 不一定能回答。用 `status` 看。
- `message` 要學生安裝 PEAS 或按「連結」時，請學生自己在「連線設定」做。
- `code` 是 `on_agent_builder` 時，這個 agent 在 Agent Builder 也有，所以沒有刪。請學生先在第 1 步換回 Agent Builder。
- 刪除會拿掉 Agent 設定、勾選，和這台電腦上和它的對話。先告訴學生對話救不回來。

## 做或改一個 agent

1. 執行 `status`，看專案有哪些 agent。有合適的就問學生要不要用它。
2. 做新的時，一次問一件事：名字、它要做什麼、說話的樣子。要改時，先重新讀檔案，因為學生也可以在 VCStage 改它。
3. 照 `references/make-agent.md` 的「Agent 設定怎麼寫」寫 `agents/<英文檔名>.md`，給學生看，請學生同意。`工具` 那一行對 PEAS 沒有作用：新的 agent 只打開「我的工具」。
4. 執行 `send <檔名>`，直到結束代碼是 0。`code` 是 `source_closed` 時，等學生裝好 PEAS 再執行。存好的檔案從下一則訊息開始算。
5. 改了名字時，把網頁裡的舊名字一起改。
6. 提醒學生把 `agents/` commit。

## 工具和模型

學生的選擇在 `agents/<檔名>.peas.json`，會進 git：

| 欄位 | 內容 |
|---|---|
| `model` | 模型的 id。沒有這個欄位時由老師的設定決定 |
| `my_tools` | 我的工具，整組打開或關掉 |
| `files`、`commands` | 這台電腦：讀寫檔案、執行指令 |
| `vans_mcp` | 勾了的 vans-mcp 工具的名字，例如 `web_search` |

勾了的工具會直接執行，不會先問學生，而警告只在視窗裡看得到。所以**要換工具或模型時，請學生自己在視窗裡做**：「連線設定」第 2 步，按 agent 的名字，選好再按「儲存」。

只有 VCStage 說這個檔案壞了，或它有 git 合併衝突時，你才改它。先問學生要哪些選擇，只修正壞掉的地方，不要多打開任何工具。

「這台電腦」的工具還要學生在這台電腦看過警告並同意，每個 agent 一次。同意的規則在 `SKILL.md` 第 6 節。

會讀別人留言的網頁，用沒有工具的 agent：請學生在視窗關掉「我的工具」，也拿掉 vans-mcp 的勾。
