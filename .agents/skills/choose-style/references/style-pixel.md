# 風格：復古像素

像舊的遊戲機：方格底、粗框、點陣的大標題和圖。適合遊戲、程式、收集和闖關的網頁。做法在 `references/styles.md`。

## 設定

```json
{
  "mode": "auto",
  "light": {
    "bg": "#dfe3f5", "panel": "#f8f8ff", "line": "#a9b0d6", "line2": "#23265a",
    "ink": "#191b46", "ink2": "#474b80", "ink3": "#5d6196",
    "accent": "#3a3fc4", "accent-soft": "#ffd84a", "accent-fill": "#3a3fc4"
  },
  "dark": {
    "bg": "#12132b", "panel": "#1d1f45", "line": "#3c4080", "line2": "#8b90e0",
    "ink": "#f0f1ff", "ink2": "#b9bdea", "ink3": "#8488bd",
    "accent": "#a5aaff", "accent-soft": "#4d3e06", "accent-fill": "#4a4fd6"
  },
  "corners": 0,
  "font": ["Consolas", "Microsoft JhengHei"],
  "font-head": ["Consolas", "Microsoft JhengHei"]
}
```

英文和數字用每個字一樣寬的 `Consolas`，中文用微軟正黑體。

## 網頁

特色是方格底、粗框、有厚度的方按鈕，和點陣的大標題與圖。

點陣是 `h1,.pic` 那一行的 `filter` 做的，它只換畫法：標題還是真的字，螢幕報讀器讀得到，換顏色或深淺時也會自己跟著變。不用寫程式，也不要把標題換成圖。瀏覽器不支援時，會看到一般的字和圖。那一行很長，照原樣放，不要換行。字小的時候會糊在一起，所以標題不要改小，也只有大標題是點陣的，其他的字是一般的字。

```css
/* 風格：復古像素 */
body{font:16px/1.6 var(--font);letter-spacing:0;color:var(--ink);background:var(--page-bg);
       background-image:linear-gradient(color-mix(in srgb,var(--page-line) 30%,var(--page-bg)) 2px,transparent 2px),
         linear-gradient(90deg,color-mix(in srgb,var(--page-line) 30%,var(--page-bg)) 2px,transparent 2px);background-size:24px 24px}
h1,h2,h3{font-family:var(--font-head,inherit);font-weight:700;line-height:1.3;letter-spacing:0}
h1{font-size:54px}
h1,.pic{filter:url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg'%3E%3Cfilter id='pixel' x='0' y='0' width='1' height='1' color-interpolation-filters='sRGB'%3E%3CfeGaussianBlur in='SourceGraphic' stdDeviation='.8' result='soft'/%3E%3CfeFlood x='1' y='1' width='1' height='1'/%3E%3CfeComposite width='3' height='3'/%3E%3CfeTile result='dots'/%3E%3CfeComposite in='soft' in2='dots' operator='in'/%3E%3CfeComponentTransfer%3E%3CfeFuncA type='linear' slope='255' intercept='-110'/%3E%3C/feComponentTransfer%3E%3CfeMorphology operator='dilate' radius='1.3'/%3E%3C/filter%3E%3C/svg%3E#pixel")}
.note{color:var(--page-ink2)}
.status,header .note{width:fit-content;padding:2px 10px;background:var(--page-panel);color:var(--ink)}
.card,.panel{background:var(--page-panel);border:3px solid var(--line2);border-radius:0;box-shadow:6px 6px 0 var(--line2)}
.card{padding:14px 12px}
.panel{padding:18px 22px}
.panel li:not(.card){border-top:3px dotted var(--page-line)!important}
button{min-width:44px;min-height:44px;padding:0 14px;border:3px solid var(--line2);border-radius:0;
       box-shadow:inset -3px -3px 0 color-mix(in srgb,var(--accent-fill) 62%,#000000),inset 3px 3px 0 color-mix(in srgb,var(--accent-fill) 65%,#ffffff);
       font:600 16px/1.3 var(--font);letter-spacing:0;background:var(--accent-fill);color:var(--on-accent);cursor:pointer}
button:hover{background:var(--accent-fill-hover)}
button.soft{background:var(--accent-soft);color:var(--ink);
       box-shadow:inset -3px -3px 0 color-mix(in srgb,var(--accent-soft) 78%,#000000),inset 3px 3px 0 color-mix(in srgb,var(--accent-soft) 60%,#ffffff)}
button:disabled{background:var(--page-line);color:var(--ink);border-color:var(--page-line);box-shadow:none;cursor:default}
input:where(:not([type=checkbox],[type=radio],[type=range])),select,textarea{min-height:44px;padding:8px 12px;font:inherit;
       color:var(--ink);background:var(--page-panel);border:3px solid var(--line2);border-radius:0}
/* 風格結束 */
```

卡片之間至少留 16 像素，影子才不會碰到下一張。

## `DESIGN.md`

- **感覺**：像舊的遊戲機，一格一格的，好玩又整齊。裝飾只有方格底、粗框和點陣的圖。
- **顏色**：淺色時，底色是淡淡的藍紫色，卡片接近白色，字是深藍色。深色時，底色和卡片是很深的藍紫色，字接近白色。主色是靛藍色，用在主要按鈕、連結和標題裡要強調的字。主色的淡色是黃色。
- **字型**：英文和數字每個字一樣寬，中文是微軟正黑體。只有大標題是點陣的，它還是真的字，不是圖。電腦沒有這些字型時，用預設的字型。
- **圓角**：方的，沒有圓角。圓形的東西保持圓形。
- **卡片**：粗框，右下有一塊實心的影子。圖是點陣的。
- **按鈕**：主要按鈕是靛藍色的底，有粗框，左上亮、右下暗，看起來有厚度。其他按鈕用黃色。停止和刪除這類按鈕可以用深色或紅色的底。
- **網頁的排法**：底是方格紙。內容放在中間一欄，直接放在方格上的小字有自己的底色。手機上也要能看。
