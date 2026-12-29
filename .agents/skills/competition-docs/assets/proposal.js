// 在企劃書畫系統架構圖。欄寬和海報不同，所以照這裡的寬度重新排，不用海報的圖。
// 結果寫在 <html data-fits>：yes 或 no。沒有架構圖時也是 yes。
(() => {
  const root = document.documentElement;
  const data = JSON.parse(document.querySelector("#data").textContent);
  const frame = document.querySelector(".architecture .frame");
  root.dataset.fits = "yes";
  if (!frame) return;
  // 用 60px 畫，印出來要是 9pt（12px）。
  const SCALE = 12 / 60;
  const COLUMN = (170 / 25.4) * 96; // A4 扣掉左右邊界，170mm
  const TALLEST = 1500; // 300px，大約 8 公分
  const drawing = frame.querySelector(".drawing");
  const host = drawing.querySelector(".diagram");
  const width = Math.floor(COLUMN / SCALE);
  drawing.style.width = `${width}px`;
  if (data.flows.length || data.links.some((link) => link.planned)) {
    Diagram.key(drawing, data);
    drawing.prepend(drawing.lastElementChild);
  }
  const diagram = Diagram.architecture(host, data, { chineseOnly: true });
  const height = Math.max(diagram.heightAt(width, 0), Math.min(diagram.heightAt(width, 0.9), TALLEST));
  if (!diagram.draw(width, height)) root.dataset.fits = "no";
  // 量好以後才縮小。文字和線還是向量，印出來一樣清楚。
  const full = drawing.offsetHeight;
  drawing.style.transform = `scale(${SCALE})`;
  Object.assign(frame.style, { width: `${width * SCALE}px`, height: `${full * SCALE}px`, overflow: "hidden" });
})();
