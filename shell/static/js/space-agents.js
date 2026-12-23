// Step 2 of the 連線設定, the list at the end: Space 裡其他的 (docs/design/make-agent.md, sections 11.2 and 11.2.2).
// These are the agents of the Space that this project does not use. The student can only use them, so no button here
// changes or deletes one.
// Other people wrote the names and the texts: esc() makes text of each of them.
const FIND_FROM = 9;   // with this many agents there is a search field

function spaceAgents(){
  if (!STATUS.logged_in || STATUS.list_error) return "";
  return `<div id="space-head">${spaceHead()}</div>${foldBody("other", `<div id="space-search">${spaceSearch()}</div>
    <div id="space-rows">${spaceRows()}</div>`)}`;
}

function spaceHead(){
  const s = SET.space;
  if (s === undefined && STATUS.space_id) return foldHead("other", `<span class="no">讀取中&hellip;</span>`);
  if (!s) return "";
  const count = s.failed && !s.agents.length ? "" : countOf(s.agents.length);
  return foldHead("other", count + (SET.reading ? ` <span class="no">讀取中&hellip;</span>` : s.failed ? ` <span class="badge bad">現在讀不到</span>` : ""),
    s.failed ? "" : againButton("重新讀取", "ghost "));
}
// It keeps the focus while VCStage reads, so it is not disabled.
const againButton = (text, look) =>
  `<button class="save ${look}small" id="space-again" aria-disabled="${!!SET.reading}" onclick="readSpaceAgain()">${SET.reading ? "讀取中&hellip;" : text}</button>`;

const spaceSearch = () => !SET.space || SET.space.agents.length < FIND_FROM ? "" :
  `<input class="find" id="space-find" type="text" placeholder="找名字、用途或編號" aria-label="在 Space 裡其他的 agent 裡找"
    autocomplete="off" value="${esc(SET.spaceFind)}" oninput="SET.spaceFind = this.value; searchSpaceAgents()">`;

function spaceRows(){
  const s = SET.space;
  if (!s) return "";
  const notes = s.notes.map(text => `<p class="small">${esc(text)}</p>`).join("")
    + detailsBox(s.details, SET.spaceOpen, "SET.spaceOpen = this.open");
  const again = s.failed ? `<div class="row">${againButton("再試一次", "")}</div>` : "";
  const rows = placedRows("other").map(one => one.at === null ? leftRow(one, whyNotInSpace(one.row)) : spaceRow(one.row, one.at)).join("");
  return `${notes || again ? `<div class="${rows ? "about" : "nobody"}">${notes}${again}</div>` : ""}
    ${rows ? `<div class="box" id="box-other"><ul class="made" id="space-list">${rows}</ul></div><p class="nobody" id="space-none" hidden></p>`
      : s.failed ? "" : `<p class="nobody">這個 Space 沒有其他的 agent。</p>`}`;
}

function spaceKey(a){ return `${a.agent_id}/${a.app_id}`; }
const whyNotInSpace = a => (SET.project || []).some(row => row.agent_id !== null && row.agent_id === a.agent_id)
  ? "它現在在「這個專案在用」。" : "平台的清單裡沒有它了。";

function spaceRow(a, i){
  const said = SET.spaceSaid && SET.spaceSaid.row === spaceKey(a) ? SET.spaceSaid : null;
  const buttons = (a.can_chat || a.must_prepare ? `<button class="save ghost small talk" id="space-talk-${esc(spaceKey(a))}" onclick="talkToSpace(${i})" ${busy() ? "disabled" : ""}>和它聊</button>` : "")
    + (a.use_text ? `<button class="save ghost small" onclick="useInPage(${i})">讓網頁用它</button>` : "");
  return `<li data-row="${esc(spaceKey(a))}">${agentName(a, `space:${spaceKey(a)}`, `openSpaceAgent(${i})`)}${a.agent_id === null ? "" : ` <span class="no">編號 ${esc(a.agent_id)}</span>`}
    ${a.purpose ? `<p class="does">${esc(a.purpose)}</p>` : ""}
    ${a.notes.map(text => `<p class="small">${esc(text)}</p>`).join("")}
    ${buttons ? `<div class="row">${buttons}</div>` : ""}
    ${!said ? "" : said.error ? `<div class="msgline err" role="status">${esc(said.error)}</div>${said.asks ? `<div class="row">
        <button class="save ghost small" onclick="SET.spaceSaid = null; renderSpaceAgents()">取消</button>
        <button class="save small" onclick="talkToSpace(${i}, true)">繼續</button></div>` : ""}`
      : `<div class="msgline okm" role="status">${said.copied ? "複製好了，請貼給 Coding Agent：" : "請複製這句話，貼給 Coding Agent："}
        <div class="say-this">${esc(a.use_text)}</div></div>`}</li>`;
}

// The name of a row. An account that cannot list the agents knows only the App.
function openSpaceAgent(i){
  const {agent_id, app_id, name} = SET.space.agents[i];
  openAgentWindow("agent", null, agent_id === null ? {app_id, name} : {agent_id, name});
}

// 「Space 裡其他的…」 of the chat: open the 連線設定 at this block. The block comes when the platform answered, so
// each render goes there until then.
let GO_TO_SPACE = false;
function openSpaceAgents(){
  GO_TO_SPACE = true;
  openSettings();
}
function goToSpaceAgents(){
  const box = document.getElementById("space-agents");
  if (!GO_TO_SPACE || !SETTINGS_OPEN || !box) return;
  (box.firstElementChild ? box : document.getElementById("set-2")).scrollIntoView({block: "start"});
  if (SET.space === undefined) return;
  GO_TO_SPACE = false;
  if (!document.activeElement?.closest("input, select, textarea")) box.querySelector("button")?.focus({preventScroll: true});
}

// Draw the block again. The search field stays while the student types in it.
function renderSpaceAgents(){
  const box = document.getElementById("space-agents");
  if (!box || !STATUS) return;
  keepPlace(() => {
    if (box.contains(document.activeElement) && document.activeElement.id === "space-find" && spaceSearch()){
      document.getElementById("space-head").innerHTML = spaceHead();
      document.getElementById("space-rows").innerHTML = spaceRows();
    } else keepFocus(box, () => { box.innerHTML = spaceAgents(); });
    findSpaceAgents();
  });
  goToSpaceAgents();
}

// The search is only in the browser: the name, the 用途 and the number. It gives how many it found.
function findSpaceAgents(){
  const list = document.getElementById("space-list");
  if (!list || !SET.space) return 0;
  const words = document.getElementById("space-find") ? SET.spaceFind.trim() : "", small = words.toLowerCase();
  let found = 0;
  placedRows("other").forEach(({row: a}, i) => {
    const fits = [a.name, a.purpose, String(a.agent_id ?? "")].some(text => text.toLowerCase().includes(small));
    list.children[i].hidden = !fits;
    if (fits) found++;
  });
  const none = document.getElementById("space-none");
  document.getElementById("box-other").hidden = !found; none.hidden = !!found;
  none.textContent = found ? "" : `沒有找到「${words}」。`;
  return found;
}

// The student typed in the search field: other rows show, so the list has another height and starts at the top.
function searchSpaceAgents(){
  let found = 0;
  delete HEIGHTS.other; TO_TOP.add("other");
  keepPlace(() => { found = findSpaceAgents(); });
  sayInLists(found ? `找到 ${found} 個` : document.getElementById("space-none").textContent);
}

// After a change of the files: a connected agent keeps what the last check said about its tools.
function withSpaceNotes(row){
  const before = SET.space && SET.space.agents.find(a => a.linked && a.linked === row.linked && spaceKey(a) === spaceKey(row));
  return before ? {...row, notes: before.notes} : row;
}

async function readSpaceAgain(){
  if (SET.reading) return;
  SET.spaceSaid = null; SET.reading = true;
  renderSpaceAgents();
  await loadProjectAgents("?again=1");
}

// withoutOld: 繼續, after VCStage said that the agent of this old project does not work any more.
async function talkToSpace(i, withoutOld = false){
  const a = SET.space.agents[i];
  SET.spaceSaid = null;
  const prepare = () => openAgentWindow("connect", null, {agent_id: a.agent_id});   // 準備好, and then the chat
  if (a.must_prepare) return prepare();
  await talkTo({...a, in_space: true, without_old: withoutOld}, (error, code) => {
    if (code === "not_prepared" && a.agent_id !== null) return prepare();
    SET.spaceSaid = {row: spaceKey(a), error, asks: code === "old_agent_gone"}; renderSpaceAgents();
  });
}

// 讓網頁用它: the Coding Agent changes the page, so the student gets a text for it.
async function useInPage(i){
  const a = SET.space.agents[i];
  const copied = await copyText(a.use_text);
  SET.spaceSaid = {row: spaceKey(a), copied};
  renderSpaceAgents();
}
