# 風格：活潑可愛

像糖果：粉紅、黃和水藍的卡片，圓圓的大按鈕。適合遊戲、社團、寵物和給小朋友看的網頁。做法在 `references/styles.md`。

## 設定

```json
{
  "mode": "auto",
  "light": {
    "bg": "#fff3f6", "panel": "#ffffff", "line": "#fbd5e0", "line2": "#f3aec3",
    "ink": "#4a2440", "ink2": "#7d5270", "ink3": "#96708a",
    "accent": "#bb245b", "accent-soft": "#ffe08a", "accent-fill": "#cf2f68"
  },
  "dark": {
    "bg": "#21131d", "panel": "#2f1c2a", "line": "#4d3045", "line2": "#7a4f6c",
    "ink": "#ffeaf1", "ink2": "#d9b3c8", "ink3": "#9c7690",
    "accent": "#ff8fb3", "accent-soft": "#574010", "accent-fill": "#cf2f68"
  },
  "corners": 2,
  "font-head": ["Noto Sans TC", "Microsoft JhengHei"]
}
```

## 網頁

特色是三種顏色輪流的卡片，和有厚度的大按鈕。粉紅跟著主色變，黃色跟著主色的淡色變，水藍是固定的。

```css
/* 風格：活潑可愛 */
body{font:16px/1.6 var(--font);letter-spacing:0;color:var(--ink);background:var(--page-bg)}
h1,h2,h3{font-family:var(--font-head,inherit);font-weight:900;line-height:1.3;letter-spacing:0}
h1{font-size:clamp(34px,7vw,46px)}
header{text-align:center}
.note,.status{color:var(--page-ink2)}
.status{background:var(--page-panel);border-radius:99px;padding:4px 16px}
.card{background:color-mix(in srgb,var(--accent-fill) 13%,var(--page-panel));border:0;border-radius:calc(14px * var(--corners));padding:16px}
.card:nth-child(3n+2){background:color-mix(in srgb,var(--accent-soft) 60%,var(--page-panel))}
.card:nth-child(3n){background:color-mix(in srgb,#2bb3c0 20%,var(--page-panel))}
.card .note{color:color-mix(in srgb,var(--page-ink2) 65%,var(--ink))}
.panel{background:var(--page-panel);border:3px solid var(--page-line);border-radius:calc(14px * var(--corners));padding:18px 22px}
.pic{background:var(--page-panel);border-radius:50%}
button{min-width:44px;min-height:44px;padding:0 18px;border:0;border-radius:99px;box-shadow:0 4px 0 color-mix(in srgb,var(--accent-fill) 70%,#000000);
       font:600 16px/1.3 var(--font);letter-spacing:0;background:var(--accent-fill);color:var(--on-accent);cursor:pointer}
button:hover{background:var(--accent-fill-hover)}
button.soft{background:var(--accent-soft);color:var(--ink);box-shadow:0 3px 0 color-mix(in srgb,var(--accent-soft) 85%,#000000)}
button:disabled{background:var(--page-panel);color:var(--page-ink2);box-shadow:none;cursor:default}
.panel button:disabled{box-shadow:inset 0 0 0 2px var(--line2)}
input:where(:not([type=checkbox],[type=radio],[type=range])),select,textarea{min-height:44px;padding:8px 18px;font:inherit;
       color:var(--ink);background:var(--page-bg);border:2px solid var(--line2);border-radius:calc(11px * var(--corners))}
/* 風格結束 */
```

## `DESIGN.md`

- **感覺**：活潑、開心，像糖果。顏色多，但是只用粉紅、黃和水藍三種。
- **顏色**：淺色時，底色是很淡的粉紅，字是深紫色。深色時，底色和卡片是很深的紫色，字是淡粉紅色。主色是桃紅色，用在主要按鈕、連結和標題裡要強調的字。主色的淡色是黃色。
- **字型**：標題用很粗的 Noto Sans TC，內文用電腦本來就有的黑體。電腦沒有 Noto Sans TC 時，標題用微軟正黑體這類的預設字型。
- **圓角**：很圓。網頁的按鈕是膠囊形，放圖的框是圓形。
- **卡片**：小卡片用粉紅、黃和水藍輪流，沒有框線。大的區域是一般的卡片底色，加粗的淡粉紅框。
- **按鈕**：主要按鈕是桃紅色的底，下面有一條深色的邊，看起來有厚度。其他按鈕用黃色。停止和刪除這類按鈕可以用深色或紅色的底。
- **網頁的排法**：開頭的標題放中間，內容放在中間一欄。手機上也要能看。
