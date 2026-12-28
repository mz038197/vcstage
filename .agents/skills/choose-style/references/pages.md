# 讓網頁跟著外觀變

網頁讀了外觀的樣式表，才會跟著變。新網頁一開始就這樣寫。舊網頁在換顏色、字型、圓角或深淺以前改。

## 網頁怎麼寫

在 `<head>` 裡、自己的 `<style>` 前面，連到樣式表。網址用 `/` 開頭，所以放在 `stage/` 的哪個資料夾都一樣：

```html
<link rel="stylesheet" href="/static/look.css">
<style>
  body{font:16px/1.6 var(--font);color:var(--ink);background:var(--page-bg)}
  h1,h2,h3{font-family:var(--font-head,inherit);line-height:1.3}
  .card{background:var(--page-panel);border:1px solid var(--page-line);border-radius:calc(12px * var(--corners))}
  .note{color:var(--page-ink2)}
  a{color:var(--accent)}
  button{min-width:44px;min-height:44px;border:0;border-radius:calc(10px * var(--corners));
         font:inherit;background:var(--accent-fill);color:var(--on-accent)}
  button:hover{background:var(--accent-fill-hover)}
  .error{color:var(--page-bad)}
</style>
```

- 其他網頁有 `/* 風格：…` 到 `/* 風格結束 */` 這一段 CSS 時，專案換過風格。新網頁也把同一段放在 `<style>` 的最後面，class 照 `references/styles.md` 的表加，這樣每一頁才是同一種風格。
- 顏色都用這些名字，不要在網頁裡自己定義同名的 `--ink` 或 `--bg`，也不要自己寫 `prefers-color-scheme` 換顏色。上面的名字已經會跟著深淺換。自己寫的規則在 VCStage 裡會跟著「一直用深色」變，但是網頁單獨開在一個分頁時，只會跟著電腦的設定。
- 專案沒有 `stage/look/` 時，樣式表也會給原本的顏色，所以網頁一定有顏色。
- 圓形和膠囊形照平常寫，例如 `50%` 和 `99px`。
- 其他能用的名字在 `shell/look.py` 的 `ORIGINAL`，例如 `--accent-soft`、`--good` 和 `--warn`。
- 只有圖表這類一定要用程式畫的東西，才用 `getComputedStyle` 讀顏色。換外觀時，這種網頁會重新載入，打到一半的字會不見。直接用 `stage/look/` 裡的圖的網頁也一樣。

## 先看有哪些網頁

看 `stage/` 和它的資料夾裡每一個 HTML 檔，也看它們用的 CSS 檔。不在左邊選單的也算。每一頁分成三種：

| 這一頁 | 怎麼做 |
|---|---|
| 已經連到 `/static/look.css`，也用上面的名字 | 不用改 |
| 還是範本原本的顏色，或沒有特別的顏色 | 照「改舊網頁」做，不用問 |
| 有為這一頁設計的顏色，例如黑底的遊戲頁 | 先問學生 |

範本原本的顏色是「改舊網頁」表格裡的那些，淺色和深色的值都在 `shell/look.py` 的 `ORIGINAL`。看不出是哪一種時，當成特別設計的，先問。

問的時候，一次說完是哪一頁、它現在是什麼顏色，再問要不要一起換。例如：「「太空遊戲」這一頁是你設計的黑底黃字。要跟著換成藍色，還是留著？」等學生回答再改那一頁。

- **一起換**：這一頁原本的設計會被換掉，所以先 commit。照 `references/restore-look.md` 第 3 步的 1 和 2 做，再把其他的都 commit，訊息寫「換外觀以前，先保存〈這一頁的名稱〉的設計」。沒有東西要 commit 時，也加 `--allow-empty` 留下這個 commit，以後才找得到是哪一頁。告訴學生這個 commit 的編號，再照「改舊網頁」做。
- **留著**：不改那一頁。在 `DESIGN.md` 的「例外」加一句，寫出是哪一頁和原因。專案沒有 `DESIGN.md` 時，寫在 `README.md` 的「專案的規則」。以後換外觀時，不用再問這一頁。

## 改舊網頁

VCStage 開著時，網頁檔一改，舞台會重新載入，還沒存的字會不見。先請學生把打到一半的東西存好。

一頁一頁做：

1. **先列清單**。改以前，把這一頁有的東西都寫下來：
   - 資料：顯示哪些資料、從哪個資料表來、每一筆有哪些欄位、總數和提示的字。
   - 按鈕和連結：上面的字，和按了會做什麼。
   - 欄位：輸入框、選單、勾選和選檔案，也包括預設值和提示的字。
   - 其他功能：問 agent、朗讀這類 AI 功能、圖片和動畫。
2. **再改樣式**。只改樣式，資料、文字和程式照原樣。
   - 在自己的 `<style>` 前面，加上 `/static/look.css` 的 `<link>`。
   - 把寫死的顏色、字型和圓角，換成上面的名字。刪掉網頁自己的 `:root` 顏色和深色的那一組，不然會和外觀的名字混在一起。寫在 `style="…"` 和程式裡的顏色也要換。
   - 範本的舊網頁用這些名字，照這個表換：

     | 舊的 | 新的 |
     |---|---|
     | `--bg` | `var(--page-bg)` |
     | `--card` | `var(--page-panel)` |
     | `--line` | `var(--page-line)` |
     | `--ink` | `var(--ink)` |
     | `--ink2` | `var(--page-ink2)` |
     | `--ink3` | `var(--page-ink3)` |
     | `--green` | `var(--accent)` |
     | `--green-bright` | `var(--page-mark)` |
     | `--green-soft` | `var(--accent-soft)` |
     | `--bad` | `var(--page-bad)` |
     | 按鈕的 `#047857`、滑鼠移上去的 `#065f46` | `var(--accent-fill)`、`var(--accent-fill-hover)` |
     | 按鈕上的白字、`--green-bright` 上的白字 | `var(--on-accent)`、`var(--page-on-mark)` |

   - 照 `DESIGN.md` 的 4 條規則，把行距、字距和按鈕的大小一起改好。
3. **逐項比對**。拿第 1 步的清單，在改好的網頁一項一項找。少了一項就補回來。再看 `git diff`：除了 `<link>` 和樣式，沒有別的改動。
4. **打開來看**。在 VCStage 打開這一頁，確認資料出現，按鈕和欄位都看得到。不要為了測試按下會改資料的按鈕。你不能看畫面時，請學生看。

完成條件：清單上每一項都還在，每一頁都連到 `/static/look.css`，或照學生的回答寫成例外。
