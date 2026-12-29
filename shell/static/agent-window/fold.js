// One group of tools that the student folds and opens (ticks.js and peas-tools.js). It starts folded: an MCP can have more
// than 20 tools. The title says how many are ticked. A group with a problem is open. To fold changes no tick.
const UNFOLDED = new Set();   // the groups that the student opened. They stay open after a save, and F5 folds them

// key: of the group, also in the next plan. isOpen: it has a problem. Gives {element, button, count(text)}.
function makeFold(key, name, isOpen, ...parts){
  const id = `group-${key}`, number = el("span", {class: "no"});
  const body = el("div", {id}, ...parts);
  const fold = el("button", {class: "unfold", type: "button", "aria-controls": id, onclick: () => {
    body.hidden ? UNFOLDED.add(key) : UNFOLDED.delete(key);
    draw(body.hidden);
  }}, el("span", {class: "name"}, name), number);
  const draw = on => { body.hidden = !on; fold.setAttribute("aria-expanded", on); };
  draw(isOpen || UNFOLDED.has(key));
  return {button: fold, count: text => { number.textContent = ` · ${text}`; },
          element: el("div", {class: "group", role: "group", "aria-label": name}, el("h3", {}, fold), body)};
}

const tickedCount = many => many ? `已勾 ${many} 個` : "沒有勾";
