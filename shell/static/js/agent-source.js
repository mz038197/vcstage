// The agent 來源 (docs/adr/0014): the choice in step 1 of the 連線設定, and the steps of a source that has no login
// and no Space. The backend says what each source has (sourceHas in util.js).
// Other people wrote the names: esc() makes text of each of them.

const SOURCES = [
  {id: "agent_builder", name: "Agent Builder",
   about: "要登入，可以和隊友共用"},
  {id: "peas", name: "PEAS",
   about: "用邀請碼，在這台電腦執行。老師可能看得到對話和檔案內容"},
];
let SOURCE_SHOWN = null;   // the source that the chat and the 連線設定 show now
let SOURCE_BUSY = false, SOURCE_MSG = "";   // why the last choice did not work

const agentTitle = () => sourceId() === "peas" ? "PEAS agent" : "Remote Agent";

// ---------- step 1
function sourceChoice(){
  const {id, problem, closed} = STATUS.source;
  const options = SOURCES.map(one => {
    const why = closed[one.id] || "", wait = !!why || SOURCE_BUSY || SENDING || waitsForInstall(one.id);
    return `<label class="source ${why ? "closed" : ""}"><input type="radio" name="agent-source" id="source-${one.id}" value="${one.id}"
      ${one.id === id && !problem ? "checked" : ""} ${wait ? "disabled" : ""} onchange="chooseSource(this.value)">
      <span><b>${one.name}</b><small>${one.about}</small>${why ? `<small class="why">${esc(why)}</small>` : ""}</span></label>`;
  }).join("");
  return `<fieldset class="sources"><legend class="sr-only">agent 在哪裡執行</legend>${options}</fieldset>
    <p class="small" id="source-wait" ${SENDING ? "" : "hidden"}>它正在回答。等它說完，或先按「停止」，才能換。</p>
    ${installNote()}
    ${problem ? `<div class="note">${esc(problem)}</div>` : ""}
    ${SOURCE_MSG ? `<div class="msgline err" role="alert">${esc(SOURCE_MSG)}</div>` : ""}${sourceQuestion()}`;
}

// confirmed: the student read which agents do not work there (source-question.js).
async function chooseSource(id, confirmed = false){
  if (SOURCE_BUSY) return;
  SOURCE_BUSY = true; SOURCE_MSG = "";
  renderSettings();
  const r = await postJSON("/api/agent-source", {source: id, confirmed});
  SOURCE_BUSY = false;
  SOURCE_ASKS = r.data.code === "agents_stay" ? {...r.data, source: id} : null;
  if (!r.ok && !SOURCE_ASKS) SOURCE_MSG = r.data.error || "沒有換。請再試一次。";
  await loadStatus();   // followSource() shows the other source
  renderSettings();
  document.getElementById(SOURCE_ASKS ? "source-no" : `source-${sourceId()}`)?.focus();
}

// During a reply nobody can change the source. dock.js calls this when that changes.
function syncSourceButtons(){
  for (const one of document.querySelectorAll("#settings [name=agent-source]"))
    one.disabled = SENDING || SOURCE_BUSY || !!STATUS?.source?.closed[one.value] || waitsForInstall(one.value);
  document.querySelectorAll("#b-peas-install").forEach(button => { button.disabled = SENDING || SOURCE_BUSY; });   // peas-install.js
  const yes = document.getElementById("source-yes");
  if (yes) yes.disabled = SENDING || SOURCE_BUSY;
  document.querySelectorAll("#source-wait").forEach(text => { text.hidden = !SENDING; });
}

// After each /api/status: the student chose another source here or in another tab, or it came with git. Show its agents and
// its chats, and nothing that belongs to the other one.
function followSource(){
  if (!STATUS || !STATUS.source || sourceId() === SOURCE_SHOWN) return;
  const isFirst = SOURCE_SHOWN === null;
  SOURCE_SHOWN = sourceId();
  SOURCE_ASKS = null;
  document.getElementById("delchat").title = sourceHas("login") ? "從平台刪除這個對話" : "刪除這個對話";
  if (isFirst) return;   // boot() loads the rest
  resetLoginData();
  Object.assign(SET, {testState: "idle", loginMsg: ""});
  PARTNER = {partner: null, agents: []}; PARTNER_NOTE = "";
  if (SENDING) PENDING_LOAD = true;   // git changed it during a reply: after the reply
  else onLoginChanged();
  if (SETTINGS_OPEN) refreshSettings(true);
}

// ---------- the steps of a source without the parts of Agent Builder
const sourceIsClosed = () => !!STATUS.source.closed[sourceId()] || lacksPeas();   // peas-install.js

function sourceStep(){
  return stepCard(1, "選擇 agent 來源", sourceChoice(), {ok: !sourceIsClosed()});
}

function peopleStep(){
  if (sourceIsClosed()) return stepCard(2, "選擇 agent", "", {locked: true});
  return stepCard(2, "選擇 agent", `<div id="project-agents">${agentList()}</div>`, {ok: !!STATUS.app_id});
}

function noLinksStep(){
  if (sourceIsClosed()) return stepCard(3, "授權 MCP 工具", "", {locked: true});
  if (sourceHas("router_link") && !STATUS.mock) return routerLinkStep();   // router-link.js
  return stepCard(3, "授權 MCP 工具", `<p>模擬模式不用授權。</p>`, {ok: true});
}
