# Agent 設定

這個資料夾放這個專案做的 agent。一個 agent 就是一個 `.md` 檔案，寫著它的名字、用途、工具和個性。VCStage 照這個檔案，在 Agent Builder 建好 agent。

你可以在「連線設定」第 2 步按「＋ 建立 agent」，VCStage 就會寫好檔案。你也可以對 Coding Agent 說：

> 用 vcstage skill 幫我做一個 agent：（想讓 agent 做的事）

> 警告：不可以在這裡寫密碼、key、token 或 Email。這些檔案會進 git，內容也會送到平台。

## 改了檔案以後

只存檔案，Agent Builder 上的 agent 不會變。要在「連線設定」第 2 步，按那個 agent 的名字，再按「看內容並建立」或「看差別並更新」。也可以請 Coding Agent 送出。

`工具` 那一行只在第一次接上工具時用。以後要換工具或模型，按 agent 的名字，在視窗裡選。工具和模型不存在這個資料夾。

送出以後不要改檔名，因為 VCStage 用檔名找建立記錄。要改 agent 的名字時，改檔案裡的 `名字`，再送出，並把網頁裡的舊名字一起改。也可以請 Coding Agent 做。

## 寫錯的時候

VCStage 會寫出是第幾行，和不能用的原因。只有寫錯的那一個檔案不能用，其他 agent 照常。

## 不要自己改的檔案

- `agents/` 裡的 `.record.json` 是建立記錄。VCStage 用它記住平台上的哪一個 agent 是這個專案做的。
- `agents.json` 是 agent 名單。

這兩種檔案只由 VCStage 寫。和 `.md` 檔案一起 commit，組員才用得到同一個 agent。
