# 風格：溫暖手作

像手工的小卡片：牛皮紙的底色、磚紅色按鈕和標楷體標題。適合點心店、手作、日記和食譜。做法在 `references/styles.md`。

## 設定

```json
{
  "mode": "auto",
  "light": {
    "bg": "#f3e8d6", "panel": "#fdf7ea", "line": "#e0cfb2", "line2": "#c9b18b",
    "ink": "#43301f", "ink2": "#765c43", "ink3": "#8b7154",
    "accent": "#9e4428", "accent-soft": "#f0d9bd", "accent-fill": "#a1462a"
  },
  "dark": {
    "bg": "#1d1611", "panel": "#291f18", "line": "#3d3026", "line2": "#6b5543",
    "ink": "#f3e8d6", "ink2": "#c9b18b", "ink3": "#8b7154",
    "accent": "#e0906f", "accent-soft": "#43261a", "accent-fill": "#a1462a"
  },
  "corners": 1.3,
  "font-head": ["Segoe UI", "DFKai-SB", "BiauKai", "標楷體"]
}
```

標題的英文和數字用 `Segoe UI`，中文用標楷體。`DFKai-SB` 是 Windows 的標楷體，`BiauKai` 是 macOS 的。

## 網頁

特色是紙膠帶、虛線和微微傾斜。卡片上面要留 12 像素以上的空間，紙膠帶才不會蓋到上一排。字多的卡片，或裡面有輸入框的卡片，不要傾斜。

```css
/* 風格：溫暖手作 */
body{font:16px/1.6 var(--font);letter-spacing:0;color:var(--ink);background:var(--page-bg)}
h1,h2,h3{font-family:var(--font-head,inherit);font-weight:700;line-height:1.3;letter-spacing:0}
h1{font-size:clamp(34px,7vw,48px)}
.note,.status{color:var(--page-ink2)}
.card,.panel{background:var(--page-panel);border:0;border-radius:calc(5px * var(--corners));
       outline:2px dashed var(--line2);outline-offset:-7px;box-shadow:0 2px 5px rgba(60,35,10,.25)}
.card{position:relative;padding:20px 18px 16px}
.card:nth-child(3n+1){transform:rotate(-.8deg)}
.card:nth-child(3n){transform:rotate(.8deg)}
.card::before{content:"";position:absolute;top:-9px;left:50%;width:74px;height:20px;margin-left:-37px;
       background:#dfa56c;opacity:.8;transform:rotate(-2deg);pointer-events:none}
.card:nth-child(even)::before{background:#9fae7d;transform:rotate(2deg)}
.panel{padding:22px 28px}
button{min-width:44px;min-height:44px;padding:0 18px;border:0;
       border-radius:calc(9px * var(--corners)) calc(7px * var(--corners)) calc(10px * var(--corners)) calc(6px * var(--corners));
       font:600 16px/1.3 var(--font);letter-spacing:0;background:var(--accent-fill);color:var(--on-accent);cursor:pointer}
button:hover{background:var(--accent-fill-hover)}
button.soft{background:var(--accent-soft);color:var(--ink)}
button:disabled{background:var(--page-line);color:var(--ink);cursor:default}
input:where(:not([type=checkbox],[type=radio],[type=range])),select,textarea{min-height:44px;padding:8px 12px;font:inherit;
       color:var(--ink);background:var(--page-bg);border:1px solid var(--line2);border-radius:calc(6px * var(--corners))}
/* 風格結束 */
```

## `DESIGN.md`

- **感覺**：溫暖、親切，像手工做的小卡片。裝飾只有紙膠帶、虛線和微微傾斜。
- **顏色**：淺色時，底色像牛皮紙，卡片是米白色，字是深咖啡色。深色時，底色和卡片是很深的咖啡色，字是米色。主色是磚紅色，用在主要按鈕、連結和標題裡要強調的字。
- **字型**：標題用標楷體，內文用電腦本來就有的黑體。電腦沒有標楷體時，標題也用黑體。
- **圓角**：左右兩欄比微圓再圓一點。網頁的卡片像剪下來的紙，角只有一點點圓。
- **卡片**：米白色的紙，裡面有一圈虛線，上面貼一段紙膠帶。小卡片微微傾斜，字多的和有輸入框的不傾斜。
- **按鈕**：主要按鈕是磚紅色的底，四個角不一樣圓。其他按鈕用淡淡的橘褐色。停止和刪除這類按鈕可以用深色或紅色的底。
- **網頁的排法**：內容放在中間一欄。卡片之間的距離大一點，留位置給紙膠帶。手機上也要能看。
