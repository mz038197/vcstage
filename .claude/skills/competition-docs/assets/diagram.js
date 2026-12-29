// 畫系統架構圖和功能流程圖。兩種圖共用同一套方塊、箭頭、標籤、字體和顏色。
//
// const drawing = Diagram.architecture(element, data, options)  或  Diagram.flow(element, data)
// drawing.heightAt(width, size)     這個大小要多高。size 0 是最小的字，1 是一般的大小。
// drawing.draw(width, height)       在這個空間裡，用放得下的最大尺寸畫。回傳有沒有放得下。
//
// Diagram.key(element, data)        架構圖的線是什麼意思。
//
// options.chineseOnly 是 true 時不畫英文，號碼和「預計」也和中文一樣大。
// 內容放不下、文字重疊、線穿過方塊或文字，都算沒有放得下。原因寫在 element 的 data-problem。
// 大小和換行都看量到的字，不假設是哪一種字體。
const Diagram = (() => {
  const SVG = "http://www.w3.org/2000/svg";
  // 縮成 A4 還看得清楚的大小（A3、300dpi 的像素）。
  const SMALLEST = { zh: 60, en: 52 };
  const STROKE = 14;
  const HEAD = 42;
  const GAP_TO_BOX = 7;
  // 圖示都是同一種粗細的線，畫在 100 x 100 的格子裡。名稱和 poster_entry.py 的 ICONS 一樣。
  const ICONS = {
    人: '<circle cx="50" cy="29" r="19"/><path d="M14 90c0-23 15-36 36-36s36 13 36 36z"/>',
    網頁: '<rect x="8" y="14" width="84" height="72" rx="10"/><path d="M8 36h84M24 54h30M24 70h52"/><path class="dot" d="M22 25h.1M36 25h.1"/>',
    手機: '<rect x="25" y="6" width="50" height="88" rx="11"/><path d="M43 78h14"/>',
    電腦: '<rect x="16" y="16" width="68" height="48" rx="8"/><path d="M6 82h88"/>',
    AI: '<path d="M42 10c4 24 12 32 34 36-22 4-30 12-34 36-4-24-12-32-34-36 22-4 30-12 34-36z"/><path d="M80 68v24M68 80h24"/>',
    資料庫: '<ellipse cx="50" cy="22" rx="36" ry="14"/><path d="M14 22v56c0 8 16 14 36 14s36-6 36-14V22M14 50c0 8 16 14 36 14s36-6 36-14"/>',
    感測器: '<circle cx="50" cy="50" r="9"/><path d="M31 31a27 27 0 0 0 0 38M69 31a27 27 0 0 1 0 38M17 17a47 47 0 0 0 0 66M83 17a47 47 0 0 1 0 66"/>',
    相機: '<path d="M16 28h16l8-13h20l8 13h16a8 8 0 0 1 8 8v42a8 8 0 0 1-8 8H16a8 8 0 0 1-8-8V36a8 8 0 0 1 8-8z"/><circle cx="50" cy="56" r="17"/>',
    聊天: '<path d="M18 12h64a10 10 0 0 1 10 10v40a10 10 0 0 1-10 10H48L28 90V72H18A10 10 0 0 1 8 62V22a10 10 0 0 1 10-10z"/><path class="dot" d="M31 42h.1M50 42h.1M69 42h.1"/>',
    通知: '<path d="M50 10c-17 0-27 12-27 28v20L12 74h76L77 58V38c0-16-10-28-27-28zM40 88h20"/>',
    雲端: '<path d="M28 80a20 20 0 0 1-3-39.800a27 27 0 0 1 51-3A21.500 21.500 0 0 1 73 80z"/>',
    通用: '<path d="M50 8l37 21v42L50 92 13 71V29zM13 29l37 21 37-21M50 50v42"/>',
  };

  const between = (low, high, size) => low + (high - low) * size;
  const sum = (values) => values.reduce((total, value) => total + value, 0);

  function make(tag, className, parent, text) {
    const element = document.createElement(tag);
    element.className = className;
    if (text !== undefined) element.textContent = text;
    parent.append(element);
    return element;
  }

  function drawSvg(tag, className, parent, attributes) {
    const element = document.createElementNS(SVG, tag);
    element.setAttribute("class", className);
    for (const [name, value] of Object.entries(attributes)) element.setAttribute(name, value);
    parent.append(element);
    return element;
  }

  // 只在詞和詞中間換行。標點和「嗎」不能在一行的開頭，左括號不能在一行的最後。
  // 數字和後面的單位不分開，例如「3 題」。「就」、「會」這類字和後面的詞不分開。
  const LEANS_ON_NEXT = /^[就才也都還又再很更最不能會要可把被讓]+$/;
  function markWords(text) {
    let result = "";
    let previous = "";
    const segmenter = new Intl.Segmenter("zh-Hant", { granularity: "word" });
    for (const { segment, isWordLike } of segmenter.segment(text)) {
      const joins = !isWordLike || !result || /^[嗎呢吧了的]$/.test(segment) || /([「『（《〈【(\[]|\d\s?)$/.test(result) || LEANS_ON_NEXT.test(previous);
      result += joins ? segment : `\u200b${segment}`;
      previous = segment;
    }
    return result.replace(/(\d) /g, "$1\u00a0");
  }

  const chinese = (parent, text) => make("div", "zh", parent, markWords(text));
  const english = (parent, text) => {
    const element = make("div", "en", parent, text);
    element.lang = "en";
    return element;
  };

  // 量測。每一行字的位置，上下只算字本身的高度，不算行距。

  function textLines(root) {
    const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
    const lines = [];
    const range = document.createRange();
    while (walker.nextNode()) {
      const node = walker.currentNode;
      if (!node.data.trim() || node.parentElement.closest("script, style")) continue;
      const style = getComputedStyle(node.parentElement);
      const size = parseFloat(style.fontSize);
      range.selectNodeContents(node);
      for (const rect of range.getClientRects()) {
        if (rect.width < 1) continue;
        const middle = rect.top + rect.height / 2;
        lines.push({
          ...{ left: rect.left, right: rect.right, size, node, element: node.parentElement },
          ...{ top: middle - size / 2, bottom: middle + size / 2 },
        });
      }
    }
    return lines;
  }

  const touches = (one, other, margin = 0) =>
    one.left < other.right - margin && other.left < one.right - margin &&
    one.top < other.bottom - margin && other.top < one.bottom - margin;

  const isInside = (inner, outer, tolerance = 1) =>
    inner.left >= outer.left - tolerance && inner.right <= outer.right + tolerance &&
    inner.top >= outer.top - tolerance && inner.bottom <= outer.bottom + tolerance;

  // 兩段不同的文字疊在一起。
  function overlaps(lines) {
    const found = [];
    for (let i = 0; i < lines.length; i += 1) {
      for (let j = i + 1; j < lines.length; j += 1) {
        if (touches(lines[i], lines[j], 3)) found.push([lines[i], lines[j]]);
      }
    }
    return found;
  }

  // 一張圖的畫布：放方塊、線和標籤，並記住位置，最後一起檢查。
  class Canvas {
    constructor(host, { chineseOnly = false } = {}) {
      Object.assign(this, { host, chineseOnly });
      host.classList.toggle("chinese-only", chineseOnly);
      host.classList.add("diagram");
    }

    start(width, height) {
      this.host.replaceChildren();
      Object.assign(this.host.style, { width: `${width}px`, height: `${height}px` });
      Object.assign(this, { width, height, boxes: [], diamonds: [], paths: [] });
      this.svg = drawSvg("svg", "lines", this.host, { width, height });
    }

    box(x, y, width, height, className) {
      const element = make("div", `box ${className}`, this.host);
      Object.assign(element.style, {
        left: `${x}px`, top: `${y}px`, width: `${width}px`, height: `${height}px`,
      });
      const box = { left: x, top: y, right: x + width, bottom: y + height, width, height, element };
      box.content = make("div", "content", element);
      box.content.style.maxWidth = `${width - 36}px`;
      this.boxes.push(box);
      return box;
    }

    diamond(x, y, width, height, planned) {
      const [cx, cy] = [x + width / 2, y + height / 2];
      drawSvg("path", `diamond ${planned ? "planned" : ""}`, this.svg, {
        d: `M${cx} ${y}L${x + width} ${cy}L${cx} ${y + height}L${x} ${cy}z`,
      });
      const element = make("div", "question", this.host);
      const diamond = { left: x, top: y, right: x + width, bottom: y + height, width, height, cx, cy, element };
      this.diamonds.push(diamond);
      return diamond;
    }

    // 沿著 points 畫線，最後一點是箭頭的尖端。
    line(points, className = "") {
      const [tip, before] = [points.at(-1), points.at(-2)];
      const [dx, dy] = [Math.sign(tip[0] - before[0]), Math.sign(tip[1] - before[1])];
      const base = [tip[0] - dx * HEAD, tip[1] - dy * HEAD];
      const drawn = [...points.slice(0, -1), [base[0] + dx * 4, base[1] + dy * 4]];
      drawSvg("path", `line ${className}`, this.svg, { d: `M${drawn.map((p) => p.join(" ")).join("L")}` });
      const half = HEAD * 0.52;
      const corners = [tip, [base[0] - dy * half, base[1] + dx * half], [base[0] + dy * half, base[1] - dx * half]];
      drawSvg("path", `head ${className}`, this.svg, { d: `M${corners.map((p) => p.join(" ")).join("L")}z` });
      this.paths.push(points);
    }

    // 文字在菱形裡面的比例，1 是剛好碰到邊。
    static reach(diamond, origin, lines) {
      return Math.max(0, ...lines.flatMap((line) =>
        [line.left, line.right].flatMap((x) => [line.top, line.bottom].map((y) =>
          Math.abs(x - origin.left - diamond.cx) / (diamond.width / 2) +
          Math.abs(y - origin.top - diamond.cy) / (diamond.height / 2)))));
    }

    // 線段佔的長方形。
    segments() {
      return this.paths.map((points) => points.slice(1).map((end, index) => {
        const start = points[index];
        const isAcross = start[1] === end[1];
        const [x, y] = isAcross ? [0, STROKE / 2] : [STROKE / 2, 0];
        return {
          left: Math.min(start[0], end[0]) - x,
          right: Math.max(start[0], end[0]) + x,
          top: Math.min(start[1], end[1]) - y,
          bottom: Math.max(start[1], end[1]) + y,
        };
      }));
    }

    fits() {
      const problem = this.findProblem();
      this.host.dataset.problem = problem;
      return !problem;
    }

    // 第一個放不下的地方，沒有就是空的。
    findProblem() {
      const origin = this.host.getBoundingClientRect();
      const all = { left: 0, top: -60, right: this.width, bottom: this.height };
      const lines = textLines(this.host).map((line) => ({
        ...line,
        ...{ left: line.left - origin.left, right: line.right - origin.left },
        ...{ top: line.top - origin.top, bottom: line.bottom - origin.top },
      }));
      const smallest = this.chineseOnly ? SMALLEST.zh : SMALLEST.en;
      const [together] = overlaps(lines);
      if (together) return `文字重疊：${together[0].node.data}／${together[1].node.data}`;
      for (const line of lines) {
        const text = line.node.data;
        const isSmall = line.element.closest(".en, .number, .planned-tag");
        if (line.size < (isSmall ? smallest : SMALLEST.zh)) return `字太小：${text}`;
        const box = this.boxes.find((box) => box.element.contains(line.element));
        const isTag = line.element.matches(".planned-tag, .corner");
        const inner = box && { left: box.left + 10, right: box.right - 10, top: box.top + 10, bottom: box.bottom - 10 };
        if (!isTag && !isInside(line, inner ?? all)) return `文字超出：${text}`;
        if (!box && this.boxes.some((other) => touches(line, other))) return `文字碰到方塊：${text}`;
        for (const diamond of this.diamonds) {
          const isOwn = diamond.element.contains(line.element);
          if (isOwn ? Canvas.reach(diamond, { left: 0, top: 0 }, [line]) > 1 : this.hitsDiamond(line, diamond)) {
            return `文字碰到菱形的邊：${text}`;
          }
        }
      }
      if (this.boxes.some((box, index) =>
        this.boxes.slice(index + 1).some((other) => touches(box, other)) ||
        this.diamonds.some((diamond) => this.hitsDiamond(box, diamond)))) return "方塊重疊";
      if (this.boxes.some((box) => !isInside(box, all))) return "方塊超出";
      const paths = this.segments();
      for (const [index, segments] of paths.entries()) {
        for (const segment of segments) {
          const crossed = lines.find((line) => touches(segment, line));
          if (crossed) return `線穿過文字：${crossed.node.data}`;
          if (this.boxes.some((box) => touches(segment, box))) return "線穿過方塊";
          if (this.diamonds.some((diamond) => this.hitsDiamond(segment, diamond))) return "線穿過菱形";
          if (paths.slice(index + 1).flat().some((other) => touches(segment, other))) return "線互相穿過";
        }
      }
      return "";
    }

    // 長方形有沒有碰到菱形。離中心最近的那一點在菱形裡面，就是碰到。
    hitsDiamond(rect, { cx, cy, width, height }) {
      const x = Math.max(rect.left, Math.min(cx, rect.right));
      const y = Math.max(rect.top, Math.min(cy, rect.bottom));
      return Math.abs(x - cx) / (width / 2) + Math.abs(y - cy) / (height / 2) < 1;
    }
  }

  // 從大到小找第一個合適的字級。都不合適時用最小的，再由 fits() 說放不下。
  function shrink(largest, smallest, works) {
    for (let size = largest; size > smallest; size -= 2) if (works(size)) return size;
    works(smallest);
    return smallest;
  }

  const contentFits = (box) =>
    box.content.scrollHeight <= box.height - 24 && box.content.scrollWidth <= box.width - 34 &&
    textLines(box.content).every((line) => {
      const outer = box.element.getBoundingClientRect();
      return line.left >= outer.left + 14 && line.right <= outer.right - 14;
    });

  // 在 heightAt 不超過 height 的時候，用最大的尺寸畫。
  function drawLargest(canvas, heightAt, drawAt, width, height) {
    for (let size = 1.6; size > -0.01; size -= 0.1) {
      const chosen = Math.max(0, size);
      if (heightAt(width, chosen) > height && chosen > 0) continue;
      canvas.start(width, height);
      drawAt(width, height, chosen);
      if (canvas.fits()) return true;
    }
    return false;
  }

  function planned(parent, place = "") {
    return make("span", `planned-tag ${place}`, parent, "預計");
  }

  // 系統架構圖

  function architecture(host, data, options = {}) {
    const canvas = new Canvas(host, options);
    const { chineseOnly } = canvas;
    const sides = [data.left, data.right];
    const mainLinks = (title) =>
      data.links.filter((link) => [link.from, link.to].includes(title) && [link.from, link.to].includes(data.main));
    const neighbourLinks = (one, other) =>
      data.links.filter((link) => [link.from, link.to].includes(one) && [link.from, link.to].includes(other));

    // 有英文時，最小的尺寸和 poster_entry.py 的 PART_HEIGHT 那幾個數字一樣。
    const LESS = chineseOnly ? 44 : 0;
    const sizes = (size) => ({
      part: between(234, 430, size) - LESS,
      link: between(158, 200, size) - LESS,
      gap: between(22, 70, size),
      neighbour: between(146, 180, size) - LESS,
      label: Math.min(76, between(60, 68, size)),
      english: Math.min(60, between(52, 55, size)),
    });

    function needs(side, size) {
      const { part, link, gap, neighbour } = sizes(size);
      return {
        parts: side.map((title) => Math.max(part, link * mainLinks(title).length)),
        gaps: side.slice(1).map((title, index) =>
          Math.max(gap, neighbour * neighbourLinks(side[index], title).length)),
      };
    }

    function heightAt(_width, size) {
      const heights = sides.map((side) => {
        const { parts, gaps } = needs(side, size);
        return sum(parts) + sum(gaps);
      });
      // 主體的字最多，兩邊的方塊很少時也要放得下字和圖示。
      return Math.max(chineseOnly ? 520 : 560, ...heights);
    }

    // 一條線的說明。回傳還沒有位置的元素。
    function label(link, scale) {
      const element = make("div", `label ${link.second ? "second" : ""}`, host);
      const first = make("div", "zh", element);
      if (link.number) make("span", "number", first, String(link.number));
      first.append(link.zh);
      first.style.fontSize = `${scale.label}px`;
      if (!chineseOnly) english(element, link.en).style.fontSize = `${scale.english}px`;
      return element;
    }

    function fillPart(box, part, isMain) {
      const content = box.content;
      const name = make("div", "name", content);
      chinese(name, part.zh);
      const nameEnglish = chineseOnly ? null : english(content, part.en);
      const role = make("div", "role", content);
      chinese(role, part.role);
      Object.assign(box, { part, isMain, name, nameEnglish, role });
    }

    function setPartText(box, big, small, role) {
      box.name.querySelector(".zh").style.fontSize = `${big}px`;
      if (box.nameEnglish) box.nameEnglish.style.fontSize = `${small}px`;
      box.role.style.fontSize = `${role}px`;
      box.role.style.marginTop = `${box.isMain ? role * 0.5 : Math.max(0, (box.height - 234 + LESS) / 14)}px`;
    }

    const LEAST_ABOVE = 84;
    const spareHeight = (box) => box.height - 40 - box.content.offsetHeight;

    // 有空間時圖示放在名稱上面，空間小時放在名稱左邊，再小就不放。
    // 最矮的方塊也放得下時才放在上面，這樣每個方塊都一樣。
    function addIcon(box, largest, spare = spareHeight(box)) {
      const svg = drawSvg("svg", "icon", box.content, { viewBox: "0 0 100 100" });
      svg.innerHTML = ICONS[box.part.icon];
      const above = Math.min(largest, spare - 16);
      const setSize = (size) => {
        svg.style.width = svg.style.height = `${size}px`;
      };
      if (above >= LEAST_ABOVE) {
        box.content.prepend(svg);
        setSize(above);
        svg.style.marginBottom = `${Math.min(28, (spare - above) / 2)}px`;
        if (box.part.planned) planned(box.element, "inside");
        return;
      }
      setSize(72);
      svg.style.margin = "0";
      box.name.prepend(svg);
      if (box.part.planned) planned(box.name);
      if (!contentFits(box)) svg.remove();
    }

    // 把多的高度先給矮的方塊，讓方塊盡量一樣高。
    function fillEvenly(heights, spare) {
      const order = [...heights].sort((a, b) => a - b);
      let level = 0;
      for (let count = 1; count <= order.length; count += 1) {
        level = (sum(order.slice(0, count)) + spare) / count;
        if (count === order.length || level <= order[count]) break;
      }
      return heights.map((height) => Math.max(height, level));
    }

    function drawAt(width, height, size) {
      const scale = sizes(size);
      const labels = data.links.map((link) => ({ link, element: label(link, scale) }));
      const widest = Math.max(...labels.map(({ element }) => element.offsetWidth));
      const both = data.right.length > 0;
      const gapWidth = Math.max(width * (both ? 0.14 : 0.22), Math.min(width * 0.196, widest + 60));
      shrink(scale.label, SMALLEST.zh, (font) => labels.every(({ element }) => {
        element.firstElementChild.style.fontSize = `${font}px`;
        return element.offsetWidth <= gapWidth - 40;
      }));
      const rest = width - gapWidth * (both ? 2 : 1);
      const partWidth = both ? Math.max(width * 0.2097, rest * 0.335) : rest * 0.42;
      const mainWidth = rest - partWidth * (both ? 2 : 1);
      const mainX = partWidth + gapWidth;
      const main = data.parts[data.main];

      const mainHeight = both ? height : Math.min(height, 900);
      const mainBox = canvas.box(mainX, (height - mainHeight) / 2, mainWidth, mainHeight, main.planned ? "planned" : "fill");
      fillPart(mainBox, main, true);
      shrink(Math.round(between(110, 170, Math.min(1, size))), 64, (big) => {
        setPartText(mainBox, big, Math.max(52, big * 0.43), Math.max(60, big * 0.42));
        return contentFits(mainBox) && mainBox.content.offsetHeight < mainHeight * 0.72;
      });
      addIcon(mainBox, between(180, 260, Math.min(1, size)));

      const placed = {};
      sides.forEach((side, sideIndex) => {
        const need = needs(side, size);
        const x = sideIndex ? mainX + mainWidth + gapWidth : 0;
        // 剩下的高度先讓方塊變高，還有剩就平均放在方塊之間。
        const spare = height - sum(need.parts) - sum(need.gaps);
        const heights = fillEvenly(need.parts, spare).map((full, index) => Math.min(full, Math.max(need.parts[index], 600)));
        const around = (height - sum(heights) - sum(need.gaps)) / side.length;
        let y = around / 2;
        side.forEach((title, index) => {
          const part = data.parts[title];
          const isSecond = mainLinks(title).length > 0 && mainLinks(title).every((link) => link.second);
          const style = [part.icon === "AI" ? "ai" : "", isSecond ? "second" : "", part.planned ? "planned" : ""];
          const box = canvas.box(x, y, partWidth, heights[index], style.join(" "));
          fillPart(box, part, false);
          placed[title] = box;
          y += heights[index] + (need.gaps[index] ?? 0) + around;
        });
      });
      const parts = Object.values(placed);
      shrink(Math.round(between(74, 98, Math.min(1.2, size))), 60, (big) => {
        for (const box of parts) {
          setPartText(box, big, Math.max(52, big * 0.6), Math.max(60, big * 0.68));
        }
        // 圖示放不到上面時，名稱旁邊要留位置給圖示或「預計」。
        const isInline = Math.min(...parts.map(spareHeight)) < LEAST_ABOVE + 16;
        return parts.every((box) => {
          const beside = isInline ? (box.part.planned ? 156 : 84) : 0;
          return contentFits(box) && box.name.querySelector(".zh").offsetWidth + beside <= partWidth - 36;
        });
      });
      const spare = Math.min(...parts.map(spareHeight));
      for (const box of parts) addIcon(box, between(110, 170, Math.min(1.3, size)), spare);

      const place = (element, x, y) => Object.assign(element.style, { left: `${x}px`, top: `${y}px` });
      sides.forEach((side, sideIndex) => {
        const [from, to] = sideIndex
          ? [mainX + mainWidth + GAP_TO_BOX, mainX + mainWidth + gapWidth - GAP_TO_BOX]
          : [partWidth + GAP_TO_BOX, mainX - GAP_TO_BOX];
        side.forEach((title, index) => {
          const box = placed[title];
          const links = labels.filter(({ link }) => mainLinks(title).includes(link));
          // 線很少時不要分得太開，才看得出是同一組。
          const slot = Math.min(box.height / links.length, 260);
          const top = box.top + (box.height - slot * links.length) / 2;
          links.forEach(({ link, element }, number) => {
            const block = element.offsetHeight + 8 + STROKE;
            const y = top + slot * number + (slot - block) / 2;
            place(element, (from + to - element.offsetWidth) / 2, y);
            const right = (link.from === data.main) === (sideIndex === 1);
            const lineY = y + block - STROKE / 2;
            canvas.line(right ? [[from, lineY], [to, lineY]] : [[to, lineY], [from, lineY]], lineClass(link));
          });
          const next = side[index + 1];
          if (!next) return;
          const vertical = labels.filter(({ link }) => neighbourLinks(title, next).includes(link));
          const [start, end] = [box.bottom + GAP_TO_BOX, placed[next].top - GAP_TO_BOX];
          const row = (end - start) / vertical.length;
          vertical.forEach(({ link, element }, number) => {
            const atRight = number % 2 === 1;
            const inset = vertical.length > 1 ? 20 : 60;
            const x = atRight ? box.right - inset : box.left + inset;
            const y = start + row * number + (row - element.offsetHeight) / 2;
            place(element, atRight ? x - 16 - element.offsetWidth : x + 16, y);
            canvas.line(link.from === title ? [[x, start], [x, end]] : [[x, end], [x, start]], lineClass(link));
          });
        });
      });
    }

    const lineClass = (link) => `${link.second ? "second" : ""} ${link.planned ? "planned" : ""}`;
    return { heightAt, draw: (width, height) => drawLargest(canvas, heightAt, drawAt, width, height) };
  }

  // 功能流程圖

  function flow(host, data) {
    const canvas = new Canvas(host);
    const isDecision = (node) => "target" in node;
    // 菱形裡面能寫字的地方比較小，所以要比步驟寬。
    const DIAMOND_WEIGHT = 1.5;
    const rows = splitRows(data.nodes);
    const positions = new Map();
    rows.forEach((row, rowIndex) => row.forEach((node, index) => {
      if (!isDecision(node)) positions.set(node.step, { rowIndex, index });
    }));

    // 太多時分成兩行。盡量讓判斷在同一行、兩行一樣多，判斷不放在一行的最後。
    function splitRows(nodes) {
      const hasRoom = (row) => sum(row.map((node) => (isDecision(node) ? DIAMOND_WEIGHT : 1))) <= 6.5;
      if (hasRoom(nodes)) return [nodes];
      const costs = [];
      for (let first = 2; first < nodes.length; first += 1) {
        const split = [nodes.slice(0, first), nodes.slice(first)];
        if (isDecision(nodes[first - 1]) || !split.every(hasRoom)) continue;
        const branched = split.filter((row) => row.some(isDecision)).length;
        const cost = branched * 1.5 + Math.abs(nodes.length - 2 * first) + (isDecision(nodes[first]) ? 0.8 : 0);
        costs.push([cost, split]);
      }
      return costs.sort((a, b) => a[0] - b[0])[0][1];
    }

    const sizes = (size) => ({
      step: between(284, 370, size),
      diamond: between(420, 500, size),
      other: between(166, 210, size),
      drop: between(56, 76, size),
      lane: between(30, 56, size),
      gap: between(84, 104, Math.min(1, size)),
    });
    const hasOther = (row) => row.some(isDecision);
    const tagSpace = 58;
    function rowHeight(row, size) {
      const { step, diamond, other, drop } = sizes(size);
      return hasOther(row) ? (diamond + step) / 2 + drop + other : step + tagSpace;
    }
    const heightAt = (_width, size) =>
      sum(rows.map((row) => rowHeight(row, size))) + (rows.length - 1) * 2 * sizes(size).lane;

    // 「不行」那條路用線畫，還是寫「接到第幾步」。線會跨行或互相穿過時用寫的。
    function usesNumbers(row, rowIndex) {
      const decisions = row.filter(isDecision);
      return decisions.some(({ target }) => target !== null && positions.get(target).rowIndex !== rowIndex) ||
        (decisions.length > 1 && decisions.some(({ target }) => target !== null));
    }
    const numbered = rows.some(usesNumbers);

    function drawAt(width, height, size) {
      const scale = sizes(size);
      const spare = Math.max(0, height - heightAt(width, size));
      const share = spare / (rows.length + 1);
      const steps = [];
      const diamonds = [];
      let top = rows.length > 1 ? 0 : spare / 2;
      let previous = null;
      const rowEnds = [];
      rows.forEach((row, rowIndex) => {
        const branched = hasOther(row);
        const middle = top + (branched ? scale.diamond / 2 : tagSpace + scale.step / 2);
        const afterDiamond = scale.gap + 84;
        const weight = sum(row.map((node) => (isDecision(node) ? DIAMOND_WEIGHT : 1)));
        const gaps = row.slice(0, -1).map((node) => (isDecision(node) ? afterDiamond : scale.gap));
        const unit = Math.min((width - sum(gaps)) / weight, 640);
        const left = width - sum(gaps) - unit * weight;
        // 方塊很少時，剩下的寬度放在方塊之間。
        const wider = gaps.length ? Math.min(left / gaps.length, 240) : 0;
        let x = rows.length > 1 ? 0 : (left - wider * gaps.length) / 2;
        const places = row.map((node, index) => {
          const nodeWidth = unit * (isDecision(node) ? DIAMOND_WEIGHT : 1);
          let shape;
          if (isDecision(node)) {
            shape = canvas.diamond(x, middle - scale.diamond / 2, nodeWidth, scale.diamond, node.planned);
            shape.zh = chinese(shape.element, node.zh);
            shape.en = english(shape.element, node.en);
            diamonds.push(shape);
          } else {
            const className = node.planned ? "planned" : node.step === 0 ? "fill" : "";
            shape = canvas.box(x, middle - scale.step / 2, nodeWidth, scale.step, className);
            shape.zh = chinese(shape.content, node.zh);
            shape.en = english(shape.content, node.en);
            shape.cx = x + nodeWidth / 2;
            if (node.planned) planned(shape.element, "outside");
            if (numbered) make("span", "number corner", shape.element, String(node.step + 1));
            steps.push(shape);
          }
          shape.node = node;
          x += nodeWidth + (gaps[index] ?? 0) + (index < gaps.length ? wider : 0);
          return shape;
        });
        places.slice(1).forEach((shape, index) => {
          const before = places[index];
          canvas.line([[before.right + GAP_TO_BOX, middle], [shape.left - GAP_TO_BOX, middle]], shape.node.planned ? "planned" : "");
        });
        if (previous) {
          // 從上一行的最後走到這一行的開頭。
          const lane = rowEnds.at(-1) + scale.lane + share / 2;
          canvas.line([
            [previous.right + GAP_TO_BOX, previous.middle], [width + 64, previous.middle], [width + 64, lane],
            [-72, lane], [-72, middle], [places[0].left - GAP_TO_BOX, middle],
          ], places[0].node.planned ? "planned" : "");
        }
        previous = { right: places.at(-1).right, middle };
        rowEnds.push(top + rowHeight(row, size));
        row.forEach((node, index) => {
          if (isDecision(node)) drawBranch(places, index, scale, middle, width, usesNumbers(row, rowIndex));
        });
        top = rowEnds.at(-1) + 2 * scale.lane + share;
      });

      shrink(Math.round(between(74, 92, Math.min(1.3, size))), 60, (font) => {
        for (const box of steps) {
          box.zh.style.fontSize = `${font}px`;
          box.en.style.fontSize = `${Math.max(52, font * 0.64)}px`;
          box.en.style.marginTop = `${font * 0.08}px`;
        }
        return steps.every((box) => contentFits(box) && !overlaps(textLines(box.element)).length);
      });
      const origin = host.getBoundingClientRect();
      for (const diamond of diamonds) {
        shrink(Math.round(between(70, 86, Math.min(1.2, size))), 60, (font) => {
          diamond.zh.style.fontSize = `${font}px`;
          diamond.en.style.fontSize = `${Math.max(52, font * 0.62)}px`;
          // 換行的地方不同，形狀就不同，所以每一種寬度都試。
          for (const part of [0.66, 0.6, 0.54, 0.48, 0.42]) {
            const wide = diamond.width * part;
            diamond.element.style.width = `${wide}px`;
            Object.assign(diamond.element.style, {
              left: `${diamond.cx - wide / 2}px`,
              top: `${diamond.cy - diamond.element.offsetHeight / 2}px`,
            });
            if (Canvas.reach(diamond, origin, textLines(diamond.element)) <= 0.985) return true;
          }
          return false;
        });
      }
    }

    function answer([zh, en], color = "") {
      const element = make("div", `label ${color}`, host);
      chinese(element, zh).style.fontSize = "62px";
      english(element, en).style.fontSize = "52px";
      return element;
    }

    function drawBranch(places, index, scale, middle, width, withNumbers) {
      const diamond = places[index];
      const { node } = diamond;
      const next = places[index + 1];
      const yes = answer(node.yes);
      yes.style.left = `${next.left - (numbered ? 44 : 18) - yes.offsetWidth}px`;
      yes.style.top = `${middle - STROKE - 6 - yes.offsetHeight}px`;
      yes.style.textAlign = "right";

      const isEnd = node.target === null;
      const isBack = !isEnd && node.target < next.node.step;
      const drawsLine = !isEnd && !withNumbers;
      const toLeft = drawsLine && isBack;
      const stepBottom = middle + scale.step / 2;
      const top = stepBottom + scale.drop;
      const y = top + scale.other / 2;
      const start = [diamond.cx, diamond.bottom + GAP_TO_BOX + 4];
      const color = `second ${node.planned ? "planned" : ""}`;
      const target = drawsLine && places.find((place) => place.node.step === node.target);

      const no = answer(node.no, "second");
      no.style.top = `${diamond.bottom - 4}px`;
      no.style.left = toLeft ? `${diamond.cx + 22}px` : `${diamond.cx - 22 - no.offsetWidth}px`;

      if (toLeft && !node.other[0]) {
        canvas.line([start, [diamond.cx, y], [target.cx, y], [target.cx, stepBottom + GAP_TO_BOX]], color);
        return;
      }

      // 別的做法放在旁邊那一步的下面。右邊最多到下一個判斷的線。
      const others = places.filter((place) => "target" in place.node && place !== diamond && place.cx > diamond.cx);
      const limit = others.length ? others[0].cx - 300 : width;
      const side = 116;
      const room = toLeft ? diamond.cx - side : limit - diamond.cx - side;
      const box = canvas.box(0, top, room, scale.other, `second ${node.planned ? "planned" : ""}`);
      const texts = node.other[0] ? node.other : isEnd ? ["結束", "End"] : ["回到", `Back to step ${node.target + 1}`];
      if (isEnd && !node.other[0]) box.element.classList.add("end");
      const first = chinese(box.content, texts[0]);
      const second = english(box.content, texts[1]);
      if (withNumbers && !isEnd) {
        const go = make("span", "go", first);
        if (node.other[0]) make("span", "", go, "→");
        make("span", "number", go, String(node.target + 1));
      } else if (isEnd && node.other[0]) {
        make("span", "go", first, "→ 結束");
      }
      first.style.whiteSpace = second.style.whiteSpace = "nowrap";
      shrink(Math.round(between(66, 80, Math.min(1, scale.other / 200))), 60, (font) => {
        first.style.fontSize = `${font}px`;
        second.style.fontSize = `${Math.max(52, font * 0.64)}px`;
        return contentFits(box);
      });
      // 方塊只要比文字寬一點，但是要碰得到往上接的線。
      let wide = Math.min(room, Math.max(420, box.content.scrollWidth + 90));
      const near = target && Math.abs(target.cx - diamond.cx) - side;
      if (target && near > 0 && near > wide - 60 && near < wide + 100) wide = Math.min(room, near + 60);
      const left = toLeft ? diamond.cx - side - wide : diamond.cx + side;
      Object.assign(box, { left, right: left + wide, width: wide });
      Object.assign(box.element.style, { left: `${left}px`, width: `${wide}px` });
      canvas.line([start, [diamond.cx, y], [toLeft ? box.right + GAP_TO_BOX : left - GAP_TO_BOX, y]], color);
      if (!target) return;
      const up = [target.cx, stepBottom + GAP_TO_BOX];
      const isAbove = target.cx > left + 20 && target.cx < box.right - 20;
      const edge = toLeft ? left - GAP_TO_BOX : box.right + GAP_TO_BOX;
      canvas.line(isAbove ? [[target.cx, top - GAP_TO_BOX + 2], up] : [[edge, y], [target.cx, y], up], color);
    }

    return { heightAt, draw: (width, height) => drawLargest(canvas, heightAt, drawAt, width, height) };
  }

  function key(parent, data) {
    const items = data.flows.map((name, index) => [index ? "second" : "", name]);
    if (data.links.some((link) => link.planned)) items.push(["dashed", "預計"]);
    const element = make("div", "key", parent);
    for (const [className, name] of items) {
      const item = make("span", className, element);
      make("i", "", item);
      item.append(name);
    }
  }

  return { architecture, flow, key, icons: ICONS, textLines, overlaps, isInside, touches, markWords, shrink };
})();
