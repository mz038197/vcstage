// Two versions of an agent side by side, with a mark on what is different (docs/design/make-agent.md, sections 7.1,
// 7.2 and 7.6). For the windows review.js and versions.js.
const FIELD_TITLES = {name: "名字", purpose: "用途", personality: "個性", tools: "工具"};
const FIELD_KEYS = Object.keys(FIELD_TITLES);
const MOST_LINES = 1500;   // above this, all lines between the first and the last different one count as different

const linesOf = text => (text || "").replace(/\r\n/g, "\n").trim().split("\n");

// How many items are the same at the start, and then at the end.
function sameEnds(one, other){
  const most = Math.min(one.length, other.length);
  let start = 0, end = 0;
  while (start < most && one[start] === other[start]) start++;
  while (end < most - start && one.at(-1 - end) === other.at(-1 - end)) end++;
  return [start, end];
}

// The numbers of the lines of one that are not in other: the longest common row of lines is not different.
function differentLines(one, other){
  const [start, end] = sameEnds(one, other);
  const mine = one.slice(start, one.length - end), theirs = other.slice(start, other.length - end);
  const found = new Set(mine.map((_, i) => start + i));
  if (mine.length > MOST_LINES || theirs.length > MOST_LINES) return found;
  const wide = theirs.length + 1, best = new Uint16Array((mine.length + 1) * wide);
  for (let i = mine.length - 1; i >= 0; i--)
    for (let j = theirs.length - 1; j >= 0; j--)
      best[i * wide + j] = mine[i] === theirs[j] ? best[(i + 1) * wide + j + 1] + 1
        : Math.max(best[(i + 1) * wide + j], best[i * wide + j + 1]);
  for (let i = 0, j = 0; i < mine.length && j < theirs.length;){
    if (mine[i] === theirs[j]){ found.delete(start + i); i++; j++; }
    else if (best[(i + 1) * wide + j] >= best[i * wide + j + 1]) i++;
    else j++;
  }
  return found;
}

// The text of one as nodes. What other does not have is in a <mark>. In a text of one line, only a part is marked.
function marked(one, other){
  const mine = linesOf(one), theirs = linesOf(other);
  if (mine.length === 1 && theirs.length === 1){
    const letters = [...mine[0]], [start, end] = sameEnds(letters, [...theirs[0]]);
    const middle = letters.slice(start, letters.length - end).join("");
    return [letters.slice(0, start).join(""), ...(middle ? [el("mark", {}, middle)] : []), letters.slice(letters.length - end).join("")];
  }
  const different = differentLines(mine, theirs);
  return mine.flatMap((line, i) => [...(i ? ["\n"] : []), different.has(i) && line ? el("mark", {}, line) : line]);
}

const sameField = (key, one, other) => linesOf(one[key]).join("\n") === linesOf(other[key]).join("\n");

// The fields that are different, side by side, and one line about the other fields.
function sideBySide(leftTitle, left, rightTitle, right){
  const side = (title, text, other) => el("div", {class: "side", tabindex: "0", role: "group", "aria-label": title},
    el("b", {}, title), el("p", {}, ...(text ? marked(text, other) : ["（沒有寫）"])));
  const keys = FIELD_KEYS.filter(key => key in left && key in right);   // 修改 has no tools
  const different = keys.filter(key => !sameField(key, left, right));
  const same = keys.filter(key => !different.includes(key)).map(key => FIELD_TITLES[key]);
  const listed = same.length < 2 ? same.join("") : `${same.slice(0, -1).join("、")}和${same.at(-1)}`;
  return [...different.flatMap(key => [el("h2", {}, FIELD_TITLES[key]),
      el("div", {class: "two"}, side(leftTitle, left[key], right[key]), side(rightTitle, right[key], left[key]))]),
    ...(same.length ? [el("p", {}, `${listed}${same.length > 1 ? "都" : ""}一樣。`)] : [])];
}

// One field of a preview. before: its old text, or null when there is no older version.
function reviewed(key, text, before){
  if (before === null || linesOf(text).join("\n") === linesOf(before).join("\n")) return el("dd", {}, linesOf(text).join("\n"));
  const old = linesOf(before), gone = differentLines(old, linesOf(text));
  const was = key === "personality" ? old.filter((_, i) => gone.has(i)).join("\n") : before;
  return el("dd", {}, ...marked(text, before), ...(was.trim() ? [el("small", {}, `原來是：${was}`)] : []));
}
