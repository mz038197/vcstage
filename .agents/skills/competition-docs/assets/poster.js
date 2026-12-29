// 把每一區排進一張 A3，再檢查全部的字和圖。
// 結果寫在 <html data-fits>：yes 或 no。<html data-tight> 是放不下的那幾區。
(() => {
  const main = document.querySelector("main");
  const find = (selector) => main.querySelector(selector);
  const data = JSON.parse(document.querySelector("#data").textContent);
  const { textLines, overlaps, isInside, markWords, shrink } = Diagram;
  const [header, why, architecture, flow, screens, footer] =
    [".header", ".why", ".architecture", ".flow", ".screens", ".footer"].map(find);
  const HEIGHT = 4961;
  // 內容最多時，每一區最多可以這麼高。加起來剛好一張。
  const MOST = new Map([[header, 560], [why, 470], [footer, 590]]);
  const MARGIN = 6;
  const tight = new Set();
  const problems = [];
  const between = (low, high, size) => low + (high - low) * Math.max(0, Math.min(1, size));

  for (const element of main.querySelectorAll("h1 span, .zh")) {
    if (!element.children.length) element.textContent = markWords(element.textContent);
  }

  // 中間的兩張圖

  function setUp(section, draw, content) {
    const host = section.querySelector(".diagram");
    return host && content ? draw(host, content) : null;
  }
  if (data.architecture) Diagram.key(architecture.querySelector("h2"), data.architecture);
  const drawings = new Map([
    [architecture, setUp(architecture, Diagram.architecture, data.architecture)],
    [flow, setUp(flow, Diagram.flow, data.flow)],
  ]);
  const FULL_WIDTH = 3148;
  const LARGEST_DIAGRAM = 1180;

  function diagramHeight(section, size) {
    const drawing = drawings.get(section);
    if (!drawing) return 200;
    const smallest = drawing.heightAt(FULL_WIDTH, 0);
    return Math.max(smallest, Math.min(drawing.heightAt(FULL_WIDTH, size), LARGEST_DIAGRAM));
  }

  // 標題和邊緣的高度，不算圖。
  function frameHeight(section) {
    const content = section.querySelector(".diagram, .pair, .empty");
    content.style.height = "0px";
    return section.offsetHeight;
  }

  // 作品名稱：先試一行，再試兩行。
  function setTitle(size) {
    const title = find("h1");
    const text = title.firstElementChild;
    const width = title.offsetWidth;
    text.style.width = "fit-content";
    const twoLines = between(150, 216, size);
    const works = (font) => {
      title.style.fontSize = `${font}px`;
      const lines = Math.round(text.offsetHeight / (font * 1.16));
      return text.offsetWidth <= width && lines <= (font > twoLines ? 1 : 2);
    };
    const font = shrink(Math.round(between(260, 340, size)), 140, works);
    if (!works(font)) tight.add("作品名稱");
  }

  // 實際畫面：圖的下面或旁邊放說明，選圖比較大的那一種。

  const UNDER = 60; // 圖和下面的說明中間。

  // 重點用框圍住，號碼放在圖的上面或下面，用線連到框。DOT 是號碼加外框的半徑。
  const DOT = 61;
  const APART = 2 * DOT + 6; // 同一邊的兩個號碼，中心至少離這麼遠。
  const ABOVE = 100; // 號碼在圖的上面時，圖要往下移這麼多。
  const BELOW = 75; // 號碼在圖的下面時，說明要再往下移這麼多。

  // 框在圖裡的比例，0 是左邊或上面，1 是右邊或下面。
  function framesOf(shot) {
    return [...shot.querySelectorAll(".frame")].map((frame) => {
      const [left, top, width, height] = ["left", "top", "width", "height"].map((name) => parseFloat(frame.style[name]) / 100);
      return { dot: frame.nextElementSibling, left, top, right: left + width, bottom: top + height, x: left + width / 2 };
    });
  }

  // 每個號碼在上面還是下面的每一種放法，好的在前面：線最短、不穿過另一個框，同一邊的號碼也不能疊在一起。
  // 兩個框沒有重疊，連線也不比自己的框寬，所以至少有一種放法的線不會穿過框。
  const sides = new Map();
  function waysToPlace(shot) {
    if (sides.has(shot)) return sides.get(shot);
    const frames = framesOf(shot);
    const height = 500; // 用比較小的圖來算，圖變大時號碼只會離得更遠。
    const width = height * Number(shot.dataset.ratio);
    const crosses = (one, isAbove, other, near) =>
      one.x > other.left - near && one.x < other.right + near &&
        (isAbove ? other.top < one.top : other.bottom > one.bottom);
    const beside = 20 / width; // 線和框線的粗細
    // 連線加白邊的一半，和 drawNumbers 一樣不比自己的框寬。圖可能比 500px 矮，所以多算一點。
    const halfLead = (one) => Math.min(15 / width, (one.right - one.left) / 2 - 1e-6);
    const cost = (choice) => {
      let total = 0;
      frames.forEach((one, index) => {
        total += choice[index] ? one.top : 1 - one.bottom;
        for (const other of frames.filter((frame) => frame !== one)) {
          // 穿過另一個框最不好。貼著它的框線時，兩個框的內容都還看得到。
          if (crosses(one, choice[index], other, halfLead(one))) total += 1000;
          else if (crosses(one, choice[index], other, beside)) total += 20;
        }
      });
      const [first, second] = frames;
      if (second && choice[0] === choice[1] && Math.abs(first.x - second.x) * width < APART) total += 10;
      return total;
    };
    const choices = [[true, true], [true, false], [false, true], [false, false]];
    const ways = choices.map((choice) => ({
      cost: cost(choice),
      marks: frames.map((frame, index) => ({ ...frame, isAbove: choice[index] })),
    })).sort((one, other) => one.cost - other.cost);
    sides.set(shot, ways);
    return ways;
  }
  const placeNumbers = (shot) => waysToPlace(shot)[0].marks;

  // 回傳「示意圖」蓋住了多少連線。
  function drawNumbers(shot, width, height, placed) {
    const marks = placed.map((mark) => ({ ...mark, at: mark.x * width }));
    const [first, second] = [...marks].sort((one, other) => one.at - other.at);
    if (second && first.isAbove === second.isAbove) {
      const more = Math.max(0, APART - (second.at - first.at)) / 2;
      first.at -= more;
      second.at += more;
    }
    // 圖很小時一格比框線還窄，所以線跟著變細，才不會蓋住旁邊的框。
    const thin = Math.min(1, width / 26 / 15, height / 16 / 15);
    shot.style.setProperty("--thin", thin);
    for (const old of shot.querySelectorAll(".leads")) old.remove();
    const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    svg.setAttribute("class", "leads");
    shot.querySelector("img").after(svg);
    for (const mark of marks) {
      const { dot, at, x, left, right, top, bottom, isAbove } = mark;
      // 連線加白邊不比自己的框寬，才不會蓋住旁邊的框。
      const lead = Math.min(20, (right - left) * width);
      mark.lead = lead;
      const y = isAbove ? -DOT : height + DOT;
      const end = isAbove ? top * height - 5 * thin : bottom * height + 5 * thin;
      for (const name of ["edge", ""]) {
        const line = document.createElementNS("http://www.w3.org/2000/svg", "line");
        line.setAttribute("class", name);
        line.style.strokeWidth = `${name ? lead : lead / 2}px`;
        for (const [key, value] of Object.entries({ x1: at, y1: y, x2: x * width, y2: end })) line.setAttribute(key, value);
        svg.append(line);
      }
      Object.assign(dot.style, { left: `${at - 46}px`, top: `${y - 46}px` });
    }
    return placeMock(shot, width, height, marks, thin);
  }

  // 「示意圖」放在不蓋住框裡的內容的地方，也盡量不蓋住連線，再來是框線，離右上角越近越好。
  // 都會蓋到時，選蓋住最少的。thin 是框線變細的比例。
  // 回傳每一條連線大約被蓋住的比例加起來，0 是都沒有經過標籤。
  function placeMock(shot, width, height, marks, thin) {
    const mock = shot.querySelector(".mock");
    if (!mock) return 0;
    const EDGE = 14;
    const [mockWidth, mockHeight] = [mock.offsetWidth, mock.offsetHeight];
    // 15 是框線加白邊，和 poster.css 一樣。
    const areas = marks.flatMap((mark) => {
      const inside = { left: mark.left * width, right: mark.right * width, top: mark.top * height, bottom: mark.bottom * height };
      const line = 15 * thin;
      const frame = { left: inside.left - line, right: inside.right + line, top: inside.top - line, bottom: inside.bottom + line };
      const ends = [mark.at, mark.x * width];
      const half = mark.lead / 2;
      const lead = { left: Math.min(...ends) - half, right: Math.max(...ends) + half, top: mark.isAbove ? 0 : inside.bottom, bottom: mark.isAbove ? inside.top : height };
      return [{ ...inside, weight: 1000 }, { ...frame, weight: 1 }, { ...lead, weight: 10, isLead: true }];
    });
    const [farX, farY] = [Math.max(0, width - mockWidth), Math.max(0, height - mockHeight)];
    const isInside = (value, far) => value >= 0 && value <= far;
    // 蓋住最少的位置一定貼著某一個框、線或圖的邊，所以只試這些位置。
    const across = [farX - EDGE, EDGE, 0, farX, ...areas.flatMap(({ left, right }) => [left - mockWidth, right, left, right - mockWidth])].filter((x) => isInside(x, farX));
    const down = [EDGE, farY - EDGE, 0, farY, ...areas.flatMap(({ top, bottom }) => [top - mockHeight, bottom, top, bottom - mockHeight])].filter((y) => isInside(y, farY));
    const covered = ({ x, y }, area) =>
      Math.max(0, Math.min(x + mockWidth, area.right) - Math.max(x, area.left)) *
      Math.max(0, Math.min(y + mockHeight, area.bottom) - Math.max(y, area.top));
    const cost = ({ x, y }) => areas.reduce((total, area) => total + area.weight * covered({ x, y }, area),
    (Math.abs(x - (farX - EDGE)) + Math.abs(y - EDGE)) / 1000);
    const spots = across.flatMap((x) => down.map((y) => ({ x, y })));
    const best = spots.reduce((one, other) => (cost(other) < cost(one) ? other : one));
    Object.assign(mock.style, { left: `${best.x}px`, top: `${best.y}px`, right: "auto" });
    const hidden = areas.filter((area) => area.isLead && area.bottom > area.top).reduce((total, area) =>
      total + covered(best, area) / ((area.right - area.left) * (area.bottom - area.top)), 0);
    if (hidden) {
      // 選完以後連線還是會經過標籤時，連線畫在標籤的上面，兩個都看得到。
      const over = shot.querySelector(".leads").cloneNode(true);
      over.classList.add("over");
      const [right, bottom] = [best.x + mockWidth, best.y + mockHeight];
      over.style.clipPath = `polygon(${best.x}px ${best.y}px, ${right}px ${best.y}px, ${right}px ${bottom}px, ${best.x}px ${bottom}px)`;
      mock.after(over);
    }
    return hidden;
  }

  // 選號碼的放法時，也看「示意圖」會不會蓋住連線。圖變小也算不好。
  function layScreen(screen, height) {
    const shot = screen.querySelector(".shot");
    if (!shot) return;
    let best;
    let first;
    for (const { cost, marks } of waysToPlace(shot)) {
      if (best && cost >= best.total) break;
      const { hidden, width } = layMarks(screen, height, marks);
      first ??= width;
      const total = cost + 50 * hidden + 50 * Math.max(0, 1 - width / first);
      if (!best || total < best.total) best = { total, marks };
    }
    layMarks(screen, height, best.marks);
  }

  function layMarks(screen, height, marks) {
    const shot = screen.querySelector(".shot");
    const captions = screen.querySelector(".captions");
    const above = marks.some((mark) => mark.isAbove) ? ABOVE : 0;
    const under = UNDER + (marks.some((mark) => !mark.isAbove) ? BELOW : 0);
    const width = screen.offsetWidth;
    const BESIDE = 80; // 圖和旁邊的說明中間，要放得下最右邊那一欄的號碼。
    const ratio = Number(shot.dataset.ratio);
    captions.className = "captions";
    captions.style.width = `${width}px`;
    const count = captions.children.length;
    captions.style.gridTemplateColumns = count > 1 ? "1fr 1fr" : "1fr";
    const below = height - captions.offsetHeight - under - above;
    const belowHeight = Math.max(10, Math.min(below, width / ratio));
    const NARROWEST = 760;
    const besideHeight = Math.min(height - Math.max(UNDER, above) - under, (width - NARROWEST - BESIDE) / ratio);
    const isBeside = besideHeight ** 2 > belowHeight ** 2 * 1.2;
    const shotHeight = isBeside ? besideHeight : belowHeight;
    const shotWidth = shotHeight * ratio;
    const used = shotWidth + BESIDE;
    Object.assign(shot.style, { width: `${shotWidth}px`, height: `${shotHeight}px` });
    if (isBeside) {
      captions.className = "captions beside";
      const captionWidth = Math.min(width - used, 900);
      const left = (width - used - captionWidth) / 2;
      captions.style.gridTemplateColumns = "1fr";
      captions.style.width = `${captionWidth}px`;
      Object.assign(shot.style, { left: `${left}px`, top: `${Math.max(above, (height - shotHeight) / 2)}px` });
      Object.assign(captions.style, { left: `${left + used}px`, top: "0", height: `${height}px` });
    } else {
      const left = (width - shotWidth) / 2;
      const top = above + Math.max(0, (height - above - shotHeight - under - captions.offsetHeight) / 2);
      Object.assign(shot.style, { left: `${left}px`, top: `${top}px` });
      Object.assign(captions.style, { left: "0", top: `${top + shotHeight + under}px`, height: "auto" });
    }
    return { hidden: drawNumbers(shot, shotWidth, shotHeight, marks), width: shotWidth };
  }

  // 圖片用滿欄寬時要多高，加上說明。
  function wantedScreens() {
    const heights = [...main.querySelectorAll(".screen")].map((screen) => {
      const shot = screen.querySelector(".shot");
      if (!shot) return 400;
      const marks = placeNumbers(shot);
      const dots = (marks.some((mark) => mark.isAbove) ? ABOVE : 0) + (marks.some((mark) => !mark.isAbove) ? BELOW : 0);
      return Math.min(900, screen.offsetWidth / Number(shot.dataset.ratio)) + 210 + dots;
    });
    return Math.max(...heights);
  }
  const FEWEST_SCREENS = Math.min(500, wantedScreens());

  // 測試結果的大數字，最多佔這一欄的四成。
  for (const number of footer.querySelectorAll(".score strong")) {
    shrink(220, 110, (font) => {
      number.style.fontSize = `${font}px`;
      return number.offsetWidth <= number.parentElement.offsetWidth * 0.42;
    });
  }

  function arrange(size) {
    main.style.setProperty("--t", Math.max(0, Math.min(1, size)));
    setTitle(size);
    const fixed = [header, why, footer].map((section) => section.offsetHeight);
    const frames = [architecture, flow, screens].map(frameHeight);
    const diagrams = [architecture, flow].map((section) => diagramHeight(section, size));
    const gap = between(20, 48, size);
    const all = [...fixed, ...frames, ...diagrams, gap * 5];
    const rest = HEIGHT - all.reduce((total, height) => total + height, 0);
    const wanted = wantedScreens();
    return { rest, wanted, gap, frames, diagrams, works: rest >= between(FEWEST_SCREENS, wanted, size) };
  }

  // 由大到小，找第一個全部放得下的大小。
  let result;
  for (let size = 1.4; size > -0.01; size -= 0.05) {
    tight.clear();
    result = arrange(Math.max(0, size));
    if (result.works) break;
  }
  let { rest, wanted, gap, frames, diagrams } = result;
  if (rest < FEWEST_SCREENS) {
    for (const [section, most] of MOST) if (section.offsetHeight > most) tight.add(section.dataset.name);
    problems.push(`少 ${Math.round(FEWEST_SCREENS - rest)}px`);
    if (!tight.size) tight.add("全部");
    rest = Math.max(rest, 300);
  }
  // 還有空間時，圖和間隔都變大一點，不留一大塊空白。
  const extra = Math.max(0, rest - wanted);
  const screenHeight = rest - extra;
  diagrams = diagrams.map((height, index) => (drawings.get([architecture, flow][index]) ? height + Math.min(extra * 0.35, 260) : height));
  const left = HEIGHT - [header, why, footer].reduce((total, section) => total + section.offsetHeight, 0)
    - frames.reduce((total, height) => total + height, 0) - diagrams[0] - diagrams[1] - screenHeight;
  gap = left / 5;

  let top = header.offsetHeight + gap;
  why.style.top = `${top}px`;
  top += why.offsetHeight + gap;
  [architecture, flow].forEach((section, index) => {
    section.style.top = `${top}px`;
    section.style.height = `${frames[index] + diagrams[index]}px`;
    if (drawings.get(section) && !drawings.get(section).draw(FULL_WIDTH, diagrams[index])) {
      tight.add(section.dataset.name);
    }
    top += frames[index] + diagrams[index] + gap;
  });
  screens.style.top = `${top}px`;
  screens.querySelector(".pair").style.height = `${screenHeight}px`;
  for (const screen of main.querySelectorAll(".screen")) layScreen(screen, screenHeight);

  // 最下面：內容少的那一欄，字大一點。
  const inner = footer.clientHeight - 2 * parseFloat(getComputedStyle(footer).paddingTop);
  for (const rows of footer.querySelectorAll(".rows")) {
    const column = rows.parentElement;
    shrink(84, 60, (font) => {
      rows.style.setProperty("--rows", `${font}px`);
      const bottom = column.lastElementChild.getBoundingClientRect().bottom - column.getBoundingClientRect().top;
      return bottom <= inner + 1 && rows.scrollWidth <= column.clientWidth;
    });
  }

  // 最後的檢查：字都在自己的那一區裡，也沒有疊在一起或太小。
  const lines = textLines(main);
  const nameOf = (line) => line.element.closest("[data-name]").dataset.name;
  for (const line of lines) {
    const box = line.element.closest("[data-column], [data-name]");
    const outer = box.getBoundingClientRect();
    const area = { left: outer.left, right: outer.right, top: outer.top, bottom: Math.min(outer.bottom, HEIGHT) };
    // 圖外面的號碼可以用到頁邊的空白。
    if (line.element.closest(".shot")) Object.assign(area, { left: outer.left - 2 * DOT, right: outer.right + 2 * DOT });
    if (box.dataset.column !== undefined) area.bottom = footer.contains(box) ? HEIGHT - 20 : area.bottom + 2;
    if (!isInside(line, area, MARGIN) || line.size < 50) {
      tight.add(nameOf(line));
      problems.push(`超出：${line.node.data}`);
    }
  }
  for (const [one, other] of overlaps(lines)) {
    tight.add(nameOf(one)).add(nameOf(other));
    problems.push(`重疊：${one.node.data}／${other.node.data}`);
  }
  const root = document.documentElement;
  // 給寫程式的人看的，學生的訊息用 data-tight。
  main.dataset.problem = problems.join("；");
  root.dataset.tight = [...tight].join(" ");
  root.dataset.fits = tight.size ? "no" : "yes";
})();
