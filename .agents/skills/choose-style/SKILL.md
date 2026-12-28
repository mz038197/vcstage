---
name: choose-style
description: >-
  換外觀 in a VCStage student project (a folder with stage/ and shell/): the logo, the name, the colours, the font, the
  round corners, or always light or dark, for VCStage and all pages together (stage/look/look.json).
  Use when the student says 「換成我的 logo」, 「名稱改成…」, 「主色換成藍色」, 「字型可愛一點」, 「圓一點」, 「一直用深色」,
  「做成像這個網站」, 「幫我選風格」 or 「我要溫暖手作」 (the name of a style), or 「外觀換回原本的」, or when VCStage shows that 外觀的設定 is wrong.
  Not for 「VCStage 壞了，幫我恢復原本的」: that is in the vcstage skill.
---

# 換外觀

外觀是名稱、logo、顏色、字型、圓角和深淺。它放在 `stage/look/`，是學生的。左右兩欄、「我的工具」、agent 的視窗和舞台的網頁，都用同一份。

這份 skill 只給 Coding Agent。Remote Agent 和 PEAS agent 停在這裡，請學生把同一句話告訴 Coding Agent。

## 對照表

先找到學生說的是哪一列。他說出一種風格的名字或感覺時，例如「我要溫暖手作」，看下面的「風格」。「要跟他要什麼」寫「不用」時，直接做。

| 學生說 | 要跟他要什麼 | 改哪裡 | 做法 |
|---|---|---|---|
| 「換成我的 logo」 | 一張圖。背景透明最好 | `stage/look/` 的 logo。左上角和分頁小圖示一起換 | `references/look-json.md` |
| 「名稱改成「小明點心店」」 | 不用 | `stage/look/` 的名稱 | `references/look-json.md` |
| 「主色換成藍色」 | 不用。說不清楚時，給他看 3 種藍色 | `stage/look/` 的顏色。淺色和深色一起配 | `references/look-json.md` |
| 「字型可愛一點」 | 不用。給他看幾種樣子 | `stage/look/` 的字型 | `references/look-json.md` |
| 「圓一點、方一點」 | 不用 | `stage/look/` 的圓角 | `references/look-json.md` |
| 「一直用深色」、「一直用淺色」 | 不用 | `stage/look/` 的深淺 | `references/look-json.md` |
| 「做成像這個網站」 | 網址。要登入時，要一張截圖 | 先看 3 種樣子，再改 `stage/look/` 和 `DESIGN.md` | `references/choose.md` |
| 「幫我選風格」 | 網頁是給誰看的、想要什麼感覺 | 先看 3 種樣子，再改 `stage/look/` 和 `DESIGN.md` | `references/choose.md` |
| 「外觀換回原本的」 | 先說會換掉什麼，等他同意 | `stage/look/` 換回原本的，`DESIGN.md` 的風格也換回來 | 只照 `references/restore-look.md` 做，不做下面的步驟 |

- 做法是 `references/choose.md` 時，先只照它做。學生選好以前，不做下面的步驟，專案也不會變。
- 學生只說「換回原本的」，看不出是外觀還是壞掉的程式時，先問他是哪一件。程式壞了，照 vcstage skill 的「恢復原本的」做，外觀會留著。
- 狀態燈、錯誤和警告的顏色有意思，不能換。改字、版面和藏起區塊不是外觀，照一般改網頁或改 `shell/` 的方法做。

## 風格

一種風格會一起換顏色、字型、圓角和網頁的樣子，不用跟學生要東西。先讀 `references/styles.md`，再讀那一種的風格檔。

| 學生說 | 樣子 | 風格檔 |
|---|---|---|
| 「我要乾淨簡單」 | 白色卡片、細線和綠色，是原本的樣子 | `references/style-clean.md` |
| 「我要溫暖手作」 | 牛皮紙、磚紅色、標楷體標題和紙膠帶 | `references/style-handmade.md` |
| 「我要活潑可愛」 | 粉紅、黃和水藍的卡片，圓圓的大按鈕 | `references/style-cute.md` |
| 「我要復古像素」 | 方格底、粗框，點陣的大標題和圖 | `references/style-pixel.md` |
| 「我要深色科技」 | 深藍底、亮藍色，資料排成清單。一直深色 | `references/style-tech.md` |
| 「我要雜誌文青」 | 明體大標題、細線和留白，第一筆放大 | `references/style-magazine.md` |

學生說的感覺很接近其中一種時，例如「像手工卡片」，先說出那一種的樣子，問他是不是這個。都不像時，告訴他現在有哪幾種，或照 `references/choose.md` 做 3 種樣子給他看。

## 步驟

1. **先讀**：專案的 `README.md` 和 `DESIGN.md`。`DESIGN.md` 有現在的風格、4 條規則和例外。沒有這個檔案時，跳過和它有關的步驟，不要自己補。
2. **搬舊顏色**：專案還沒有 `stage/look/look.json` 時，這是第一次換外觀。先照 `references/old-shell-colours.md` 做，只換名稱、logo 或深淺時也一樣。學生以前可能直接改過 `shell/` 的顏色。
3. **讓網頁跟著變**：要換顏色、字型、圓角或深淺時，先照 `references/pages.md` 的「先看有哪些網頁」做。只換名稱或 logo 時跳過，因為網頁不用它們。
4. **改設定**：照 `references/look-json.md` 改。只改學生說的那幾項，其他的照原樣留著。換風格時，第 3、4 和 6 步都照 `references/styles.md` 做。
5. **檢查**：在專案資料夾執行下面的指令。它看設定有沒有寫錯，也看淺色和深色的字清不清楚。它列出問題時，改好再執行，直到它說沒有問題。只有一種例外：它說看不清楚的兩個顏色，這次都沒有要換，例如學生只換 logo 或名稱。這時不要改顏色，告訴學生是哪裡看不清楚，問他要不要改。

   ```
   uv run --no-sync python -X utf8 .agents/skills/choose-style/scripts/check_look.py
   ```

6. **改 `DESIGN.md`**：「現在的風格」有不再對的句子時，例如「主色是綠色」，改成新的樣子。只寫文字，不寫顏色的數字。
7. **請學生看**：VCStage 開著時，大約一秒就會自己換上，不用重新整理。請他看左右兩欄和每一頁。告訴他換了什麼，以後說「外觀換回原本的」就能換回來。

完成條件：檢查沒有問題，或只剩第 5 步的例外而且學生知道了，學生的每一頁都跟著變，或照他的回答寫成例外，網頁的資料、按鈕和欄位一個都沒有少。

不要改這份 skill。更新 VCStage 時，你的修改可能要和新版合併。恢復原本的會把它換回原版。
