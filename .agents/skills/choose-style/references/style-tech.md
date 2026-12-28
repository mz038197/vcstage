# 風格：深色科技

像控制台：深藍底配亮藍色，資料排成一列一列的清單。適合數據、程式、遊戲戰績和工具網頁。做法在 `references/styles.md`。

## 設定

```json
{
  "mode": "dark",
  "light": {
    "bg": "#edf2f8", "panel": "#ffffff", "line": "#d0dbe8", "line2": "#9db0c6",
    "ink": "#13202f", "ink2": "#46586d", "ink3": "#6b7d93",
    "accent": "#0b6494", "accent-soft": "#d3eaf8", "accent-fill": "#0b6494"
  },
  "dark": {
    "bg": "#0c1220", "panel": "#141c2e", "line": "#25314a", "line2": "#3a4a69",
    "ink": "#e6edf8", "ink2": "#9fb0cb", "ink3": "#7f91ae",
    "accent": "#5cc8ff", "accent-soft": "#12344c", "accent-fill": "#5cc8ff"
  },
  "corners": 0.5
}
```

這種風格一直是深色，電腦用淺色時也一樣，換以前先告訴學生。他想要淺色時，把 `mode` 改成 `"light"`；想跟著電腦時，改成 `"auto"`。改了以後，`DESIGN.md` 的「淺色和深色」也要一起改。

標題和內文都用原本的字型，所以沒有 `font` 和 `font-head`。

## 網頁

特色是資料清單和亮藍色的數字。

`.card` 會自己排成一欄，每張卡片裡的東西排成一列：圖、說明、數字、按鈕。選擇器裡的 `#_#_#_` 不是打錯，它讓這些規則蓋過網頁原本的格線，又不會讓藏起來的東西跑出來，所以照原樣放。網頁的 `<main>` 裡剛好是 `<header>`、放卡片的一塊和一個 `panel` 時，螢幕夠寬就分成左右兩欄。卡片裡是表單或很長的文字時，不適合排成一列，把註解「一張卡片排成一列」下面的四行拿掉。

```css
/* 風格：深色科技 */
body{font:16px/1.6 var(--font);letter-spacing:0;color:var(--ink);background:var(--page-bg)}
h1,h2,h3{font-family:var(--font-head,inherit);font-weight:600;line-height:1.3;letter-spacing:0}
h1{font-size:clamp(30px,6vw,36px)}
.note,.status{color:var(--page-ink2)}
b,output{font-family:'Cascadia Mono',Consolas,var(--font)}
.card b:not(:is(button,a):not(.card) b),.panel b:not(:is(button,a):not(.card) b,button + b){color:var(--accent)}
.card,.panel{background:var(--page-panel);border:1px solid var(--page-line)}
.card{padding:13px 16px}
.card + .card{border-top:0}
:nth-child(1 of .card:not(tr,td,th,[hidden],[style*="display:none"],[style*="display: none"])){border-top:1px solid var(--page-line);border-top-left-radius:calc(12px * var(--corners));border-top-right-radius:calc(12px * var(--corners))}
:nth-last-child(1 of .card:not(tr,td,th,[hidden],[style*="display:none"],[style*="display: none"])){border-bottom-left-radius:calc(12px * var(--corners));border-bottom-right-radius:calc(12px * var(--corners))}
.panel{border-radius:calc(12px * var(--corners))}
.panel{padding:18px 22px;border-top:2px solid var(--accent)}
.pic{background:var(--page-bg);border-radius:calc(8px * var(--corners))}
:has(> .card):not(table,thead,tbody,tfoot,tr,[hidden],#_#_#_){display:block}
/* 一張卡片排成一列 */
.card:not(tr,td,th,[hidden],#_#_#_){display:flex;flex-wrap:wrap;align-items:center;gap:8px 12px}
.card > :where(p,span,div):not(.pic){min-width:5.2em}
.card > .pic + *,.card > :first-child:not(.pic,input){flex:1 1 8em}
.card > button:last-child{margin-left:auto}
/* 左邊清單，右邊一塊 */
@media (min-width:900px){
main:has(> header:first-child + :nth-last-child(2) .card):has(> .panel:last-child):not([hidden]){max-width:none;display:grid;grid-template-columns:minmax(0,1fr) 310px;gap:22px;align-items:start}
main:has(> header:first-child + :nth-last-child(2) .card):has(> .panel:last-child) > header{grid-column:1/-1}
main:has(> header:first-child + :nth-last-child(2) .card) > :nth-child(2),main:has(> header:first-child + :nth-last-child(2) .card) :has(> .card){margin:0!important}
main:has(> header:first-child + :nth-last-child(2) .card) > .panel:last-child:not(table,[hidden],#_#_#_){display:block}
main:has(> header:first-child + :nth-last-child(2) .card) > .panel:last-child > * + *{margin-top:12px}
main:has(> header:first-child + :nth-last-child(2) .card) > .panel:last-child li:not([hidden],#_#_#_){display:flex;flex-wrap:wrap}
main:has(> header:first-child + :nth-last-child(2) .card) > .panel:last-child li > :first-child{flex:1}
main:has(> header:first-child + :nth-last-child(2) .card) > .panel:last-child li > :nth-child(n+3){flex:1 0 100%;text-align:right}
}
button{min-width:44px;min-height:44px;padding:0 18px;border:0;border-radius:calc(8px * var(--corners));
       font:600 16px/1.3 var(--font);letter-spacing:0;background:var(--accent-fill);color:var(--on-accent);cursor:pointer}
button:hover{background:var(--accent-fill-hover)}
button.soft{background:var(--accent-soft);color:var(--ink)}
button:disabled{background:var(--page-line);color:var(--ink);cursor:default}
input:where(:not([type=checkbox],[type=radio],[type=range])),select,textarea{min-height:44px;padding:8px 12px;font:inherit;
       color:var(--ink);background:var(--page-bg);border:1px solid var(--line2);border-radius:calc(8px * var(--corners))}
/* 風格結束 */
```

## `DESIGN.md`

- **感覺**：冷靜、清楚，像控制台。沒有花樣，讓數字最顯眼。
- **顏色**：底色是很深的藍色，卡片亮一點，字接近白色。主色是亮藍色，用在主要按鈕、連結、數字和標題裡要強調的字。改用淺色時，底色是很淡的藍灰色，卡片是白色，主色是深一點的藍色。
- **淺色和深色**：一直用深色，不跟著電腦換。淺色的那一組也配好了，想要時請 Coding Agent 改。
- **字型**：用電腦本來就有的字型，Windows 上的中文是微軟正黑體。重要的數字用每個字一樣寬的英文字型。
- **圓角**：比微圓再方一點。圓形的東西保持圓形。
- **卡片**：一筆資料一列，用細線隔開，排成一張清單。大的區域上面有一條亮藍色的線。
- **按鈕**：主要按鈕是亮藍底配深色的字。其他按鈕用很深的藍色。停止和刪除這類按鈕可以用深色或紅色的底。
- **網頁的排法**：清單在左邊，總計或表單在右邊。螢幕窄的時候，右邊的移到下面。手機上也要能看。
