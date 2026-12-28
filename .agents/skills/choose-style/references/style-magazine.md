# 風格：雜誌文青

像雜誌的一頁：明體大標題、細線和留白，第一筆放大。適合作品集、文章、攝影、咖啡店和菜單。做法在 `references/styles.md`。

## 設定

```json
{
  "mode": "auto",
  "light": {
    "bg": "#f6f7f7", "panel": "#f6f7f7", "line": "#d3d8da", "line2": "#a9b2b6",
    "ink": "#1b2429", "ink2": "#56636a", "ink3": "#6c787e",
    "accent": "#27496b", "accent-soft": "#e0e7ec", "accent-fill": "#27496b"
  },
  "dark": {
    "bg": "#14191c", "panel": "#14191c", "line": "#2f383d", "line2": "#5b686f",
    "ink": "#e9edef", "ink2": "#a5b0b6", "ink3": "#7d898f",
    "accent": "#a3c4e4", "accent-soft": "#22323f", "accent-fill": "#33608d"
  },
  "corners": 0,
  "font-head": ["Georgia", "Noto Serif TC", "PMingLiU", "新細明體", "Songti TC"]
}
```

標題的英文和數字用 `Georgia`，中文用明體。`PMingLiU` 是 Windows 的新細明體，`Songti TC` 是 macOS 的。

## 網頁

特色是明體大標題、細線、留白，和放大的第一筆。最重要的那一筆本來就在第一個時最好看，但是不要為了好看改資料的順序。

`.card` 會自己排好：第一筆在左邊放大，其他的在右邊一筆一列。選擇器裡的 `#_#_#_` 不是打錯，它讓這些規則蓋過網頁原本的格線，又不會讓藏起來的東西跑出來，所以照原樣放。放大的是看得到的第一筆，用 `hidden` 或 `style` 藏起來的會跳過。螢幕窄的時候，全部排成一欄。卡片裡是表單或很長的文字時，不適合排成一列，把註解「一張卡片排成一列」下面的四行，和「第一筆放大」那一段拿掉。

```css
/* 風格：雜誌文青 */
body{font:16px/1.6 var(--font);letter-spacing:0;color:var(--ink);background:var(--page-bg)}
h1,h2,h3{font-family:var(--font-head,inherit);font-weight:600;line-height:1.3;letter-spacing:0}
h1{font-size:clamp(38px,8vw,58px);font-weight:500}
header{padding-bottom:22px;border-bottom:1px solid var(--ink)}
.note,.status{color:var(--page-ink2)}
.card b:not(:is(button,a):not(.card) b),.panel b:not(:is(button,a):not(.card) b,button + b),.panel output{font-family:var(--font-head,inherit);font-size:26px;font-weight:400}
.card,.panel{background:var(--page-bg);border:0;border-radius:0}
.card{padding:11px 0;border-bottom:1px solid var(--page-line)}
.panel{padding:0}
:has(> .card):not(table,thead,tbody,tfoot,tr,[hidden],#_#_#_){display:block}
/* 一張卡片排成一列 */
.card:not(tr,td,th,[hidden],#_#_#_){display:flex;flex-wrap:wrap;align-items:center;gap:8px 12px}
.card > :where(p,span,div):not(.pic){min-width:5.2em}
.card > .pic + *,.card > :first-child:not(.pic,input){flex:1 1 8em}
.card > button:last-child{margin-left:auto}
/* 第一筆放大 */
@media (min-width:800px){
:has(> .card:first-child + .card):not(table,thead,tbody,tfoot,tr,[hidden],#_#_#_){display:grid;grid-template-columns:minmax(0,320px) minmax(0,1fr)!important;gap:0 40px!important}
:has(> .card:first-child + .card) > .card{grid-column:2}
:has(> .card:first-child + .card) > :nth-child(1 of .card:not(tr,td,th,[hidden],[style*="display:none"],[style*="display: none"])){grid-column:1;grid-row:1/span 5;align-content:space-between;padding:20px 0}
:has(> .card:first-child + .card) > :nth-child(1 of .card:not(tr,td,th,[hidden],[style*="display:none"],[style*="display: none"])) > .pic{flex:1 0 100%;height:260px;background:var(--accent-soft)}
:has(> .card:first-child + .card) > :nth-child(1 of .card:not(tr,td,th,[hidden],[style*="display:none"],[style*="display: none"])) > .pic > *{width:100%;height:210px;object-fit:contain}
:has(> .card:first-child + .card) > :nth-child(1 of .card:not(tr,td,th,[hidden],[style*="display:none"],[style*="display: none"])) > .pic + *{flex:1 0 100%}
:has(> .card:first-child + .card) > :nth-child(1 of .card:not(tr,td,th,[hidden],[style*="display:none"],[style*="display: none"])) > .pic + * + *{flex:1}
:has(> .card:first-child + .card) > :nth-child(1 of .card:not(tr,td,th,[hidden],[style*="display:none"],[style*="display: none"])) :is(h2,h3){font-size:30px}
header:has(> h1 + .note:last-child):not([hidden]){display:grid;grid-template-columns:minmax(0,1fr) 280px;gap:0 40px;align-items:end}
header:has(> h1 + .note:last-child) > :not(h1,.note:last-child){grid-column:1/-1}
header > h1 + .note:last-child{font-size:15px;line-height:1.9}
}
button{min-width:44px;min-height:44px;padding:0 18px;border:1px solid var(--accent-fill);border-radius:0;
       font:500 16px/1.3 var(--font);letter-spacing:0;background:var(--accent-fill);color:var(--on-accent);cursor:pointer}
button:hover{background:var(--accent-fill-hover)}
button.soft,.card button{background:var(--page-bg);color:var(--accent);border-color:var(--accent)}
button.soft:hover,.card button:hover{background:var(--accent-soft);color:var(--accent)}
button:disabled,.card button:disabled{background:var(--page-bg);color:var(--page-ink2);border-color:var(--page-line);cursor:default}
input:where(:not([type=checkbox],[type=radio],[type=range])),select,textarea{min-height:44px;padding:8px 4px;font:inherit;
       color:var(--ink);background:var(--page-bg);border:0;border-bottom:1px solid var(--line2);border-radius:0}
/* 風格結束 */
```

## `DESIGN.md`

- **感覺**：安靜、有質感，像雜誌的一頁。用字的大小和留白來分輕重，不用裝飾。
- **顏色**：淺色時，底色是很淡的灰白色，卡片和底色一樣，字接近黑色。深色時，底色和卡片是帶一點藍的黑色，字接近白色。主色是深藍色，用在主要按鈕、連結和標題裡要強調的字。深色時，連結和強調的字用淡一點的藍色。
- **字型**：標題和重要的數字，英文用 Georgia，中文用明體。內文用電腦本來就有的黑體。電腦沒有明體時，標題也用黑體。
- **圓角**：方的，沒有圓角。圓形的東西保持圓形。
- **卡片**：沒有框，也沒有自己的底色，一筆一筆用細線隔開。第一筆放大，圖也放大。
- **按鈕**：最重要的按鈕是深藍底白字。卡片裡的和其他的按鈕只有細框。停止和刪除這類按鈕可以用深色或紅色的底。
- **網頁的排法**：開頭是很大的標題，下面一條細線。第一筆在左邊，其他的在右邊一筆一列。四周多留白。手機上排成一欄。
