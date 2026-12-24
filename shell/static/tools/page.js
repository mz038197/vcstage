// The list of the tools, the chosen tool, and the update when a file changes. Loads LAST.

const LIST_EVERY_MS = 1000;   // a change of a file must show within two seconds
const FIRST_TOOL = "用 vcstage skill 幫我做一個工具：（想讓工具做的事）";

let TOOLS = null;      // the last /api/tools list; null = no answer yet
let CHOSEN = null;     // tool_name of the tool on the screen
let SHOWN = "";        // the JSON of that tool, to draw only a change
let ASKING = false;
let SAVES = 0;         // how many saves and restores changed TOOLS: an older list must not replace them

const chosenTool = () => TOOLS.find(tool => tool.tool_name === CHOSEN);

async function refresh(){
  if (ASKING || document.hidden) return;
  ASKING = true;
  const saves = SAVES;
  const r = await getJSON("/api/tools");
  ASKING = false;
  say(r.ok ? "" : r.status === 0 ? r.data.error + restartHint()
    : r.data.message || r.data.error || `VCStage 回覆了錯誤（HTTP ${r.status}）。`);
  if (!r.ok || saves !== SAVES || JSON.stringify(r.data.tools) === JSON.stringify(TOOLS)) return;
  TOOLS = r.data.tools;
  show();
}

// After a restart VCStage has another address for this page, so only a reload of the web page helps.
function restartHint(){
  return hasUnsaved() ? "如果 VCStage 重新開始過，請先複製你的文字，再重新整理網頁。"
                      : "如果 VCStage 重新開始過，請重新整理網頁。";
}

// The answer of a save or a restore has the tool as the list gives it. Show it now, not after the next list.
function replaceTool(tool){
  SAVES++;
  TOOLS = TOOLS.map(old => old.tool_name === tool.tool_name ? tool : old);
  show();
}

function say(problem){
  const box = document.getElementById("problem");
  if (box.textContent !== problem) box.textContent = problem;
  box.hidden = !problem;
}

function show(){
  if (EDIT) EDIT.gone = !chosenTool();   // the file is not there: the text of the student stays on the screen
  else if (!chosenTool()) CHOSEN = TOOLS.length ? TOOLS[0].tool_name : null;
  showNoTools();
  showList();
  updateEdit();
  if (EDIT && EDIT.gone) return;
  const tool = chosenTool(), now = JSON.stringify(tool) || "";
  document.getElementById("tool").hidden = !tool;
  if (now === SHOWN) return;   // the change was in another tool: keep the scroll and the selection
  SHOWN = now;
  if (tool){ showAgentSide(tool); showCodeSide(tool); updateTry(); }
}

function showList(){
  const list = document.getElementById("tool-list");
  const focused = list.contains(document.activeElement) ? document.activeElement.dataset.tool : null;
  list.replaceChildren(...TOOLS.map(tool => el("button", {
    type: "button", class: "pick-tool", "data-tool": tool.tool_name, "aria-pressed": tool.tool_name === CHOSEN,
    onclick: () => choose(tool.tool_name),
  }, tool.title, ...(tool.usable ? [] : [" ", el("span", {class: "authbadge none"}, "不能用")]))));
  const again = [...list.children].find(button => button.dataset.tool === focused);
  if (again) again.focus();   // the button of the keyboard user was drawn again
}

function choose(name){
  if (EDIT){
    if (name === CHOSEN || EDIT.saving) return;
    if (hasUnsaved()) return showLeave(TOOLS.find(tool => tool.tool_name === name));
    endEdit();
  }
  DONE = {version: "", say: ""};
  CHOSEN = name;
  show();
}

function showNoTools(){
  const box = document.getElementById("no-tools");
  box.hidden = TOOLS.length > 0;
  if (!box.hidden) box.replaceChildren(
    el("p", {}, "你還沒有工具。把這句話貼給 Coding Agent，把括號換成你想做的事："),
    el("p", {class: "first-tool"}, FIRST_TOOL),
    copyButton("複製", FIRST_TOOL));
}

refresh();
setInterval(refresh, LIST_EVERY_MS);
document.addEventListener("visibilitychange", refresh);
