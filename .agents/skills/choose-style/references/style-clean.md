# 風格：乾淨簡單

VCStage 原本的樣子：白色卡片、細線和綠色。什麼網頁都適合。做法在 `references/styles.md`。

## 設定

這種風格就是原本的值，所以不用寫顏色和字型。以前寫過的要拿掉。

```json
{
  "mode": "auto",
  "corners": 1
}
```

## 網頁

特色是細線卡片，不加別的裝飾。

```css
/* 風格：乾淨簡單 */
body{font:16px/1.6 var(--font);letter-spacing:0;color:var(--ink);background:var(--page-bg)}
h1,h2,h3{font-family:var(--font-head,inherit);line-height:1.3;letter-spacing:0}
h1{font-size:clamp(30px,6vw,40px)}
.note,.status{color:var(--page-ink2)}
.card,.panel{background:var(--page-panel);border:1px solid var(--page-line);border-radius:calc(12px * var(--corners))}
.card{padding:14px}
.panel{padding:18px 22px}
.pic{background:color-mix(in srgb,var(--accent-soft) 45%,var(--page-panel));border-radius:calc(10px * var(--corners))}
button{min-width:44px;min-height:44px;padding:0 18px;border:0;border-radius:calc(9px * var(--corners));
       font:600 16px/1.3 var(--font);letter-spacing:0;background:var(--accent-fill);color:var(--on-accent);cursor:pointer}
button:hover{background:var(--accent-fill-hover)}
button.soft{background:var(--accent-soft);color:var(--ink)}
button:disabled{background:var(--page-line);color:var(--ink);cursor:default}
input:where(:not([type=checkbox],[type=radio],[type=range])),select,textarea{min-height:44px;padding:8px 12px;font:inherit;
       color:var(--ink);background:var(--page-bg);border:1px solid var(--line2);border-radius:calc(9px * var(--corners))}
/* 風格結束 */
```

## `DESIGN.md`

- **感覺**：乾淨、安靜，讓內容最清楚。不放只為了好看的裝飾。
- **顏色**：淺色時，底色是很淺的灰，卡片是白色，字接近黑色。深色時，底色和卡片接近黑色，字是淺色。主色是綠色，只用在重要的地方，例如主要按鈕、連結和現在打開的頁面。
- **字型**：用電腦本來就有的字型，Windows 上的中文是微軟正黑體。標題用同一種字型，只是比較大、比較粗。
- **圓角**：微圓。左右兩欄的圓角小一點，網頁上的卡片大一點。圓形的東西保持圓形。
- **卡片**：用細線框起來。網頁上的大卡片可以加很淡的影子。
- **按鈕**：主要按鈕是綠底白字。其他按鈕大多用淺色的底或細線框，不要和主要按鈕搶。停止和刪除這類按鈕可以用深色或紅色的底。
- **網頁的排法**：內容放在中間一欄，四周留白。手機上也要能看。
