// Step 2 of the 連線設定: the one list of all agents of the Space (docs/adr/0013). A row is one line: a light, the name, how
// many pages use it, and one button. The window of the agent (agent-window/agent.js) has the rest.
// The backend gives the order and the Agent 狀態. project-agents.js reads the list, and agent-list-place.js scrolls it.
// Other people wrote the names: esc() makes text of each of them.
const FIND_FROM = 9;    // with this many agents there is a search field
const MOST_ROWS = 7;    // with more rows the list scrolls (style.css, #agent-box)

// ---------- fold. The browser keeps what the student chose
const FOLD_KEY = "foldAgents";
let IS_OPEN = true;           // also when the browser has no record of it
let OPEN_FOR_NOW = false;     // open until the 連線設定 closes: there is a row to show. The choice of the student stays
try { IS_OPEN = localStorage.getItem(FOLD_KEY) !== "0"; } catch(e){}   // the browser keeps nothing
const isUnfolded = () => OPEN_FOR_NOW || IS_OPEN;

function toggleFold(){
  IS_OPEN = !isUnfolded(); OPEN_FOR_NOW = false;
  try { localStorage.setItem(FOLD_KEY, IS_OPEN ? "1" : "0"); } catch(e){}
  renderProjectAgents();
}

// ---------- the parts
function agentList(){
  return `<div id="agents-head">${agentsHead()}</div>
    <div class="foldbody" id="agents-body" ${isUnfolded() ? "" : "hidden"}><div id="agents-search">${agentsSearch()}</div>
      <div id="agent-rows">${agentRows()}</div>${otherPages(canChange())}</div>`;
}
const canChange = () => isLoggedIn() && !STATUS.list_error;   // without a login the list is only to look at

function agentsHead(){
  return `<div class="sethead"><h3 class="fold"><button type="button" class="nologin" id="fold-agents" aria-expanded="${isUnfolded()}"
      aria-controls="agents-body" onclick="toggleFold()"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M9 5l7 7-7 7"/></svg>
      <span class="line"><span class="name">Agent 設定</span> <span class="no">${agentsCount()}</span></span></button></h3>
      <button class="save small" id="make-agent" onclick="makeAgent()" ${canChange() && SET.window.url ? "" : "disabled"}>＋ 建立 agent</button></div>
    ${SET.window.problem ? `<div class="note">${esc(SET.window.problem)}</div>` : ""}
    <p class="talk-why" ${SENDING ? "" : "hidden"}>${esc(waitToSwitch())}</p>
    ${SET.talkAsks ? `<div class="note" role="alert"><p>${esc(SET.talkAsks.error)}</p><div class="row">
      <button class="save ghost small" onclick="answerTalk(false)">取消</button>
      <button class="save small" onclick="answerTalk(true)">繼續</button></div></div>` : ""}
    ${SET.projectNote ? `<div class="note">${esc(SET.projectNote)}${
      detailsBox(SET.projectDetails, SET.projectOpen, "SET.projectOpen = this.open")}${SET.noAnswer ? `<div class="row">${againButton()}</div>` : ""}</div>` : ""}
    ${SET.limits.map(text => `<p class="small">${esc(text)}</p>`).join("")}`;
}
// It keeps the focus while VCStage reads, so it is not disabled.
const againButton = () => `<button class="save ghost small" id="agents-again" aria-disabled="${SET.reading}" onclick="readAgain()">${
  SET.reading ? "讀取中&hellip;" : "再試一次"}</button>`;

// Without an answer of the platform no row has a state, so then nothing counts as failed.
function agentsCount(){
  if (SET.project === null || (STATUS.logged_in && !SET.checked)) return "讀取中&hellip;";
  const failed = SET.project.filter(a => a.agent_state === "failed").length;
  return SET.project.length ? `${SET.project.length} 個${failed ? `，${failed} 個失敗` : ""}` : "還沒有";
}

function readAgain(){
  if (SET.reading) return;
  SET.projectOpen = false;
  loadProjectAgents("?again=1");
  renderProjectAgents();
}

// ---------- the search: only in the browser
const hasSearch = () => (SET.project || []).length >= FIND_FROM;
const agentsSearch = () => !hasSearch() ? "" :
  `<input class="find" id="agents-find" type="text" placeholder="找名字、用途或編號" aria-label="找 agent"
    autocomplete="off" value="${esc(SET.find)}" oninput="SET.find = this.value; searchAgents()">`;

// The agents that the student looks for, each with its index in SET.project.
function foundAgents(){
  const words = hasSearch() ? SET.find.trim().toLowerCase() : "";
  return (SET.project || []).map((a, i) => [a, i]).filter(([a]) =>
    [a.name, a.purpose, String(a.agent_id ?? "")].some(text => text.toLowerCase().includes(words)));
}

function searchAgents(){
  TO_TOP = true;
  keepPlace(() => { document.getElementById("agent-rows").innerHTML = agentRows(); });
  breatheTogether();
  const found = foundAgents().length;
  sayInLists(found ? `找到 ${found} 個` : nobodyFound());
}
const nobodyFound = () => `沒有找到「${SET.find.trim()}」。`;

// ---------- the rows
function agentRows(){
  if (SET.project === null) return `<p class="meta">讀取中&hellip;</p>`;
  if (!SET.project.length) return "";   // the title says 還沒有
  const found = foundAgents();
  if (!found.length) return `<p class="nobody">${esc(nobodyFound())}</p>`;
  const scrolls = found.length > MOST_ROWS ? `class="box scrolls" role="region" tabindex="0" aria-label="agent 清單，可以捲動"` : `class="box"`;
  return `<div id="agent-box" ${scrolls}><ul class="agents">${found.map(([a, i]) => agentRow(a, i)).join("")}</ul></div>`;
}

// The same agent has the same key in each new list. Its ids bring the focus back.
const rowKey = a => a.file !== null ? `file:${a.file}` : a.in_space ? `space:${a.agent_id}/${a.app_id}` : `name:${a.name}`;

// 「查看」 does the same as the name, so Tab goes only to the name. 「和它聊」 has the same id: the focus stays when one becomes the other.
function agentRow(a, i){
  const [look, say] = AGENT_LIGHTS[a.agent_state] || ["off", noLight()], key = esc(rowKey(a)), name = esc(a.name);
  const spoken = [name, numberText(a)].filter(Boolean).join(" ");   // the label of a button takes the place of its text
  const pages = new Set([...a.pages, ...a.unnamed_pages].map(page => page.file)).size;
  return `<li data-row="${key}">${light(key, look, say, false)}
    <span class="named"><button type="button" class="who" id="who-${key}" aria-haspopup="dialog" aria-describedby="light-${key}" onclick="openAgent(${i})">${name}${numberOf(a)}</button>${
      a.made_by_agent ? `<span class="by">· 由 agent 建立</span>` : ""}</span>
    <span class="no">${pages ? `用在 ${pages} 頁` : ""}</span>
    ${a.agent_state === "ok"
      ? `<button type="button" class="save ghost small do talk" id="do-${key}" aria-label="和它聊 ${spoken}" onclick="talkToAgent(SET.project[${i}])" ${busy() ? "disabled" : ""}>和它聊</button>`
      : `<button type="button" class="save ghost small do nologin" id="do-${key}" aria-label="查看 ${spoken}" aria-haspopup="dialog" tabindex="-1" onclick="openAgent(${i})">查看</button>`}</li>`;
}
const noLight = () => !STATUS.logged_in ? "還沒登入，所以不知道" : SET.checked ? "現在讀不到" : "讀取中…";

// An account that cannot list the agents knows only the App.
function openAgent(i){
  const {file, name, in_space, agent_id, app_id} = SET.project[i];
  openAgentWindow("agent", file, file !== null ? {} : !in_space ? {name} : agent_id === null ? {app_id, name} : {agent_id, name});
}

// withoutOld: 繼續, after VCStage said that the agent of this old project does not work any more.
async function talkToAgent(a, withoutOld = false){
  SET.talkAsks = null;
  if (!a.in_space) return talkTo(a);
  await talkTo({...a, without_old: withoutOld}, (error, code) => {
    if (code === "not_prepared" && a.agent_id !== null) return openAgentWindow("connect", null, {agent_id: a.agent_id});   // 準備好, and then the chat
    if (code !== "old_agent_gone") return showPartnerNote(error);
    SET.talkAsks = {agent: a, error};
    renderProjectAgents();
  });
}

function answerTalk(yes){
  const {agent} = SET.talkAsks;
  SET.talkAsks = null;
  renderProjectAgents();
  if (yes) talkToAgent(agent, true);
}

// ---------- draw
function renderProjectAgents(){
  const box = document.getElementById("project-agents");
  if (!box || !STATUS) return;
  keepPlace(() => {
    if (document.activeElement?.id === "agents-find" && hasSearch()){   // the field stays while the student types in it
      document.getElementById("agents-head").innerHTML = agentsHead();
      document.getElementById("agent-rows").innerHTML = agentRows();
    } else keepFocus(box, () => { box.innerHTML = agentList(); });
  });
  breatheTogether();
  goToList();
}

// During a reply nobody can change the agent of the chat. dock.js calls this when that changes.
function syncTalkButtons(){
  document.querySelectorAll("#project-agents .talk").forEach(button => { button.disabled = busy(); });
  document.querySelectorAll("#project-agents .talk-why").forEach(text => {
    text.hidden = !SENDING; text.textContent = waitToSwitch();
  });
}
