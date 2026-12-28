# 外觀換回原本的

這件事只換外觀。它和「恢復原本的」不同：

| 學生說 | 換回什麼 | 外觀 |
|---|---|---|
| 「外觀換回原本的」 | `stage/look/`、`DESIGN.md` 的風格，和以前改在 `shell/` 的顏色 | 換回 VCStage 原本的樣子 |
| 「VCStage 壞了，幫我恢復原本的」 | 全部的範本檔案，照 vcstage skill 做 | `stage/look/` 和 `DESIGN.md` 都留著 |

照順序做。學生同意以前，什麼都不要改。

## 1. 列出會換掉什麼

看這四個地方：

- **`stage/look/`**：`look.json` 裡的每一項，和資料夾裡的每一個檔案。也找 `stage/` 的網頁有沒有用到這些圖或字型檔。
- **`DESIGN.md`**：「現在的風格」這一段。
- **舞台的網頁**：有沒有 `/* 風格：…` 到 `/* 風格結束 */` 這一段 CSS。風格是「乾淨簡單」的不算。
- **`shell/`**：照 `references/old-shell-colours.md` 的「找出改過的地方」做。以前改在這裡的顏色、字型、圓角、名稱和 logo 都要列出來。`<clone>` 先留著，第 4 步要用。

四個地方都是原本的樣子時，告訴學生現在就是原本的外觀，刪掉 `<clone>`，到這裡結束。

## 2. 告訴學生，等他同意

用白話說清楚，再問能不能換：

- 會換掉的每一項，例如「小明點心店」這個名稱、你的 logo、粉紅色、標楷體和很圓的圓角。以前改在 `shell/` 的，也要一項一項說。
- 會留著的：網頁的內容、資料、工具、agent 和程式。學生以前選「留著」的那幾頁，特別設計的顏色也留著。
- 以前選「一起換」的特別設計的頁，會變成 VCStage 原本的顏色，不會變回當時的設計。用 `git log --oneline --grep=換外觀以前` 找出是哪幾頁，一頁一頁說出來。學生想要當時的設計時，從那個 commit 找回那一頁的樣式，資料和按鈕用現在的。
- 會先 commit 現在的東西，所以後悔時找得回來。

學生想留下一部分時，例如 logo，照他說的留著，只換其他的。他不同意時，什麼都不要換，刪掉 `<clone>`，到這裡結束。

## 3. 先 commit 學生現在的東西

1. 專案沒有自己的 git，或 git 沒有名字和 Email 時，照 `.agents/skills/vcstage/references/update-vcstage.md` 裡同一件事的做法，先問學生。沒有 git 就不能保存，所以先不要換。
2. 執行 `git status --short`。名字用 `.env` 開頭的檔案（`.env.example` 除外）和放金鑰的檔案，不可以放進 commit。有這種檔案時，先告訴學生。
3. 把其他的都 commit，訊息寫「外觀換回原本的以前，先保存現在的樣子」。沒有東西要 commit 時，用現在最後一個 commit。
4. 執行 `git ls-files stage/look`，確認第 1 步列出的每一個檔案都在裡面。少了哪一個時，多半是 `.gitignore` 擋住了，用 `git add -f` 加進去，再 commit。
5. 記下這個 commit 的編號。

完成條件：會換掉的東西都在這個 commit 裡。做到以前，不要做下一步。

## 4. 換回原本的

1. **`stage/look/`**：刪掉 `look.json`，和第 1 步列出、沒有網頁在用的 logo 和字型檔。網頁還在用的檔案留著。資料夾空了就一起刪。學生要留下一部分時，只從 `look.json` 拿掉其他的項目。
2. **`DESIGN.md`**：把「現在的風格」這一段，換成 `<clone>/DESIGN.md` 裡的同一段。4 條規則、例外和學生加的其他內容都不動。學生的檔案沒有這一段時，把說到舊外觀的句子列給他看，問能不能改。沒有 `<clone>` 時，告訴學生這一段還沒換回來，有網路時再做。
3. **`shell/`**：第 1 步有找到時，照 `references/old-shell-colours.md` 的「把原本的放回 `shell/`」做。這次不用搬到 `stage/look/`。
4. 刪掉 `<clone>`，再確認它不在了。

讀外觀的網頁會自己變回原本的顏色。只有第 1 步找到的風格 CSS 要改：整段換成 `references/style-clean.md` 的那一段，紙膠帶、點陣的標題和重排的卡片這類的樣子才會不見。class、文字和程式都不動。

## 5. 檢查，再告訴學生

1. 執行 `git status --short`。改掉的只有 `stage/look/`、`DESIGN.md`、換掉風格 CSS 的網頁，和 `shell/` 裡說過的檔案。
2. 請學生看左右兩欄、分頁小圖示和每一頁。
3. 告訴他換回了什麼、留著什麼，和第 3 步的 commit 編號。換回以後的樣子還沒有 commit，問他要不要現在 commit。不要自己 push。

## 學生後悔時

`<commit>` 是第 3 步記下的編號。忘了時，用 `git log --oneline -- stage/look` 找。

1. 外觀或 `DESIGN.md` 後來又改過時，先告訴學生那些修改會不見，等他同意，再照第 3 步 commit。
2. 執行 `git checkout <commit> -- stage/look`。那一個 commit 有 `DESIGN.md` 時，也用 `git show <commit>:DESIGN.md` 看以前的「現在的風格」，把那一段放回來。網頁的風格 CSS 換過時，也從那個 commit 找出那一段放回來，網頁的其他部分用現在的。
3. 以前的顏色在 `shell/` 時，用 `git show <commit>:shell/static/css/style.css` 找出來，照 `references/old-shell-colours.md` 的「搬到 `stage/look/look.json`」放進外觀，不要放回 `shell/`。
4. 執行 `SKILL.md` 第 5 步的檢查。
