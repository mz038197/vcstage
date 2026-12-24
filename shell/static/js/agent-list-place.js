// What the student sees of the list of step 2 (agent-list.js): each new list keeps its place, and the list goes to the row of
// a new agent, or of the agent that a page needs. The backend gives the order, and it does not change with the state.

const topOf = element => element.getBoundingClientRect().top;
const rowElement = key => [...document.querySelectorAll("#settings [data-row]")].find(li => li.dataset.row === key);

// The 連線設定 opened, or there is a new login.
function startList(){
  OPEN_FOR_NOW = false; TO_TOP = true;
  NEED_SEEN = GO_TO_ROW = STATES_SAID = null; WORK_DONE = false;
}

// ---------- each render keeps what the student sees in its place
let TO_TOP = false;   // the next list starts at the top

function keepPlace(draw){
  const pane = document.getElementById("settings"), view = pane.getBoundingClientRect(), was = pane.scrollTop;
  const isSeen = element => { const at = element.getBoundingClientRect(); return at.bottom > view.top + 1 && at.top < view.bottom; };
  const box = document.getElementById("agent-box"), rows = box && box.offsetHeight ? [...box.querySelectorAll("li")] : [];
  const top = box ? Math.max(topOf(box), view.top) : 0;
  const row = rows.find(li => li.contains(document.activeElement)) || rows.find(li => li.getBoundingClientRect().bottom > top + 1 && isSeen(li));
  const before = row && {key: row.dataset.row, inBox: topOf(row) - topOf(box), inPane: topOf(row)};
  const scroll = box ? box.scrollTop : 0;
  // in the pane: the field or button with the focus, or else the first thing that shows
  const focused = document.activeElement, hasFocus = pane.contains(focused) && isSeen(focused), focusedTop = hasFocus ? topOf(focused) : 0;
  const step = [...pane.children].find(one => one.id && isSeen(one) && topOf(one) >= view.top), stepTop = step && topOf(step);

  draw();
  if (!view.height) return;
  const nowBox = document.getElementById("agent-box"), nowRow = before && rowElement(before.key);
  if (nowBox){
    nowBox.scrollTop = TO_TOP ? 0 : scroll;
    if (nowRow && !TO_TOP) nowBox.scrollTop += topOf(nowRow) - topOf(nowBox) - before.inBox;
    TO_TOP = false;
  }
  const now = document.activeElement;
  const [element, place] = hasFocus && pane.contains(now) && now.tagName === focused.tagName ? [now, focusedTop]
    : was === 0 ? [null, 0] : nowRow ? [nowRow, before.inPane] : [step, stepTop];
  if (!element) return;
  pane.scrollTop = was;
  pane.scrollTop += topOf(element) - place;
}

// ---------- the list goes to one row
let NEED_SEEN = null;     // the number of the hint (page-hint.js) whose row showed already
let GO_TO_ROW = null;     // the key of the row to show, when the list is complete and the 確認視窗 is closed
let ROWS_BEFORE = null;   // the rows when the 確認視窗 opened
let WORK_DONE = false;    // the window changed an agent, and the list did not come yet

// The page needs this row: go there, but not while the student works in the 連線設定.
function followNeed(needed){
  if (!needed) NEED_SEEN = null;
  if (!SETTINGS_OPEN || !needed?.agent || needed.number === NEED_SEEN) return;
  const {file, name} = needed.agent;
  const row = (SET.project || []).find(a => !a.in_space && a.file === file && (file !== null || a.name === name));
  if (!row) return;
  NEED_SEEN = needed.number;
  if (!document.getElementById("settings").contains(document.activeElement)) GO_TO_ROW = rowKey(row);
}

const rememberRows = () => { ROWS_BEFORE = SET.project && new Set(SET.project.map(rowKey)); WORK_DONE = false; };

function followNewRow(){
  if (!WORK_DONE) return;
  WORK_DONE = false;
  const made = ROWS_BEFORE && (SET.project || []).find(a => a.file !== null && !ROWS_BEFORE.has(rowKey(a)));
  if (made) GO_TO_ROW = rowKey(made);
}

// Not before the platform answered: a new agent gets its place then.
function goToRow(){
  if (!GO_TO_ROW || AGENT_WINDOW || !SETTINGS_OPEN || SET.reading) return;
  const key = GO_TO_ROW;
  GO_TO_ROW = null;
  if (!isUnfolded() || !foundAgents().some(([a]) => rowKey(a) === key)){   // it does not show now
    OPEN_FOR_NOW = true; SET.find = "";
    renderProjectAgents();
  }
  rowElement(key)?.scrollIntoView({block: "nearest"});   // in the list, and in the 連線設定
}

// The chat sent the student here: 看全部的 agent…. Each render goes there until the platform answered.
let GO_TO_LIST = false;
function openAgentList(){
  GO_TO_LIST = true;
  openSettings();
}
function goToList(){
  const title = document.getElementById("fold-agents");
  if (!GO_TO_LIST || !SETTINGS_OPEN || !title) return;
  if (!isUnfolded()){ OPEN_FOR_NOW = true; return renderProjectAgents(); }
  title.scrollIntoView({block: "start"});
  if (SET.reading || (STATUS.logged_in && !SET.checked)) return;
  GO_TO_LIST = false;
  if (!document.activeElement?.closest("input, select, textarea")) title.focus({preventScroll: true});
}

// ---------- one short sentence for a screen reader. It never reads the whole list again
let STATES_SAID = null;   // key: the Agent 狀態 that the student heard about last

function sayInLists(text){ document.getElementById("lists-say").textContent = text; }

function sayNewStates(){
  if (SET.noAnswer) return;   // then nobody knows the states
  const before = STATES_SAID, rows = SET.project || [];
  STATES_SAID = new Map(rows.map(a => [rowKey(a), a.agent_state]));
  if (!before || AGENT_WINDOW || !SETTINGS_OPEN) return;   // the 確認視窗 says its result itself
  const news = rows.filter(a => a.agent_state && before.get(rowKey(a)) && before.get(rowKey(a)) !== a.agent_state);
  if (news.length) sayInLists(news.length === 1 ? `${news[0].name}：${AGENT_LIGHTS[news[0].agent_state][1]}` : `${news.length} 個 agent 的狀態改變了`);
}
