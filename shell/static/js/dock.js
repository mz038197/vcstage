// Chat dock (right column): the Session list, the chat log and the message box.
// The dock holds everything about the agent:
//   - the chat: one Session per conversation. The platform, or for PEAS this computer (docs/adr/0014), keeps every
//     Session and its 對話記錄 (docs/adr/0002); the backend keeps only the current id.
//     The 對話清單 lists them; "新對話" drops the id so the next message makes a new one.
//   - the connection chip in the header, which opens the connection settings in the dock.
//   - the re-login card: after a restart only the password is gone, so the student
//     types it here instead of going through the settings again.

const CHAT = [];   // {role:"user", text, images} | {role:"agent", text, pending, activity, stopped, error, code, details, open}
                  // | {role:"note", text}: a line of VCStage, for example after a delete. Only on the screen.
                  // refused: this note is about the message before it. The next message takes that one out of the Session.
                  // details: the 詳細內容 of a platform error. open: the student opened it.
                  // activity: the newest agent 動態 of a pending reply ({activity, tool, text}), or null.
                  // It is only on the screen: it is not saved, and it goes away when the reply ends.
                  // stopped: the student clicked 停止. "（已停止）" is only on the screen (docs/adr/0005).
                  // notices: what the agent could not use ({notice, link}, shell/peas_client.py). Only on the screen too.
                  // images: the 圖片 of a message, or nothing (chat-images.js). notKept: only the screen has this message.
let SENDING = false;
let CURRENT_REPLY = null;  // while SENDING: {id, abort: AbortController, request: the POST /api/chat/stop or null, reply}
let SESSIONS = [];        // the 對話清單: [{id, name, updated}], newest first
let CURRENT = null;       // the open Session id; null = no Session yet: the next message makes one
let SESSIONS_FOR = "";    // agentKey() when the 對話清單 was read
let LIST_ERROR = "";      // why agents.json cannot be used: the chat stops and shows it
let NO_AGENT = false;     // the project has no agent to chat with: the chat stops and says what to do
let LINKED = true;        // isLinked() when the chat was drawn
let SETTINGS_OPEN = false;
let PARTNER = {partner: null, agents: []};   // the 聊天對象 and who can take its place (/api/chat/partner)
let PARTNER_TOOLS = "";     // what the 聊天對象 finds with 我的工具 here, when it was made somewhere else
let PARTNER_GONE = false;   // the 聊天對象 does not work any more: the student must choose another one
let PARTNER_NOTE = "";      // why the last 換人 did not work, or that another tab did it
let MENU_OPEN = false;      // the menu of 和誰聊
let WHO_HTML = "";          // what renderWhoBar() wrote last
let NEXT_PARTNER = "";      // 和它聊 of the 確認視窗 during a reply: the name of who takes over after it
const waitToSwitch = () => NEXT_PARTNER ? `等它說完，就會換成和「${NEXT_PARTNER}」聊。不想等的話，請按「停止」。`
  : "等它說完，或先按「停止」，才能換人。";

// ---------- 連線狀態
// "ok": the platform and the chosen App answered (/api/connection). "checking": no answer yet.
// "unreachable": the platform did not answer. "agent": the App's agent failed its health check,
// or the App is gone. "unknown": the App's health check gave no clear answer; chat may still work.
// "relogin": everything is set, only the password is gone (or the token expired).
// "no_agent": logged in, but there is nobody to chat with.
// "setup": first run, or an agent with no App, or a broken agents.json. "offline": the local program did not answer.
// "unlinked": PEAS has no key that works, so nobody can answer until 連結 in step 3. For PEAS, "ok" means that the router
// accepts the key, and "unknown" that it gave no clear answer.
// "elsewhere": the page is not open at the local address of the computer that runs VCStage (docs/adr/0007).
const PLATFORM_CONN = {ok: "ok", unreachable: "unreachable", agent_broken: "agent", app_missing: "agent", unknown: "unknown"};
function connState(){
  if (LOCAL_URL) return "elsewhere";
  if (!STATUS) return "offline";
  if (isConfigured() && !isLinked()) return "unlinked";
  if (isConfigured()) return PLATFORM_CONN[PLATFORM] || "checking";
  if (isLoggedIn() && STATUS.no_agent) return "no_agent";
  if (isLoggedIn() && STATUS.partner === "gone") return "agent";
  if (!isLoggedIn() && STATUS.email && STATUS.space_id
      && (STATUS.app_id || STATUS.no_agent || STATUS.partner === "gone")) return "relogin";
  return "setup";
}
const CONN_TEXT = {ok: "已連線", checking: "檢查連線中…", unreachable: "連不到 Agent Builder",
                   agent: "agent 有問題", unknown: "無法確認 agent", relogin: "需要登入",
                   setup: "尚未設定", no_agent: "還沒有 agent", offline: "連不到本機程式", unlinked: "還沒連結", elsewhere: "不能在這台電腦聊天"};
const connText = s => s === "unknown" && !sourceHas("login") ? "無法確認 router"
  : s === "unlinked" && STATUS.link === "expired" ? "要重新連結" : CONN_TEXT[s];

// loadStatus() calls this after every STATUS change; the dock calls it when its view changes.
function syncConn(){
  const s = connState();
  if (s === "elsewhere") showElsewhere();
  for (const id of ["conn-dot", "conn-dot2"]) document.getElementById(id).className = "dot " + s;
  document.getElementById("conn-dot2").title = connText(s);
  document.getElementById("conn-text").textContent = connText(s);
  document.getElementById("dock-title").textContent = SETTINGS_OPEN ? "連線設定" : agentTitle();
  const needsLogin = s === "relogin" && !SETTINGS_OPEN;
  document.body.classList.toggle("needs-login", needsLogin);
  renderRelogin(needsLogin);
  const broken = STATUS && STATUS.list_error || "";
  const nobody = !!(STATUS && STATUS.no_agent), linked = isLinked();
  if (broken !== LIST_ERROR || nobody !== NO_AGENT || linked !== LINKED){
    LIST_ERROR = broken; NO_AGENT = nobody; LINKED = linked;
    syncChatLog(); syncSessions();
  }
  followSource();   // agent-source.js
  followInstall();   // peas-install.js
}

// ---------- 聊天對象 (docs/design/make-agent.md, section 11.5)
async function loadPartner(){
  const r = await getJSON("/api/chat/partner");
  if (!r.ok) return;
  const before = JSON.stringify(PARTNER);
  PARTNER = r.data;
  if (JSON.stringify(PARTNER) === before) return;
  PARTNER_TOOLS = ""; renderWhoBar(); loadPartnerTools();
  if (!SENDING) syncChatLog();   // an error in the chat lists who can take its place
}

async function loadPartnerTools(){
  const who = JSON.stringify(PARTNER.partner);
  const r = PARTNER.partner && isLoggedIn() ? await getJSON("/api/chat/partner/tools") : null;
  if (who !== JSON.stringify(PARTNER.partner)) return;   // the student chose another one before this answer came
  PARTNER_TOOLS = r && r.ok && r.data.note || "";
  renderWhoBar();
}

// Why this agent cannot chat, or "". agent.why is from the files. The last check of the list also knows what the platform says.
function cannotChat(agent){
  const row = (SET.project || []).find(a => a.app_id === agent.app_id && a.name === agent.name);
  if (row?.state === "no_parent") return row.text;
  return agent.why || (row && !row.can_chat ? row.label || "現在不能聊天" : "");
}
const isPartner = agent => !!PARTNER.partner && PARTNER.partner.app_id === agent.app_id && PARTNER.partner.name === agent.name;

function renderWhoBar(){
  const el = document.getElementById("whobar"), now = PARTNER.partner, usable = now && now.state !== "gone" && !PARTNER_GONE;
  const shown = isLoggedIn()   // an old project has no names
    && (PARTNER.agents.length || now || (STATUS.no_agent && hasSpace()));
  if (!shown || busy()) MENU_OPEN = false;
  const item = (agent, i) => {
    const why = cannotChat(agent), on = usable && isPartner(agent);
    return `<button type="button" role="menuitemradio" aria-checked="${!!on}" tabindex="-1"
      ${why ? `aria-disabled="true"` : `onclick="talkTo(PARTNER.agents[${i}])"`}><i>${on ? "✓" : ""}</i><span>${esc(agent.name)}${numberOf(agent)}${
      why ? `<small>${esc(why)}</small>` : ""}</span></button>`;
  };
  const html = !shown ? "" :
    `<div class="line"><span class="lab" id="who-lab">和誰聊</span><button type="button" class="whobtn" id="whobtn"
      aria-haspopup="menu" aria-expanded="${MENU_OPEN}" aria-controls="whomenu" aria-labelledby="who-lab who-now"
      onclick="toggleWhoMenu(!MENU_OPEN)" ${busy() ? "disabled" : ""}><span id="who-now">${usable ? esc(now.name) + numberOf(now) : "請選一個"}</span
      ><span aria-hidden="true">▾</span></button></div>
    ${usable && PARTNER_TOOLS ? `<p>${esc(PARTNER_TOOLS)}</p>` : ""}
    ${SENDING ? `<p>${esc(waitToSwitch())}</p>` : ""}${PARTNER_NOTE ? `<p role="status">${esc(PARTNER_NOTE)}</p>` : ""}
    ${now && now.state === "replaced" ? `<p>專案的「${esc(now.name)}」換成新的了。
      <button class="sessbtn" onclick="talkTo(PARTNER.partner.new)" ${busy() ? "disabled" : ""}>和新的聊</button></p>` : ""}
    <div class="whomenu" id="whomenu" role="menu" aria-labelledby="who-lab" ${MENU_OPEN ? "" : "hidden"}>${PARTNER.agents.map(item).join("")
      }<button type="button" role="menuitem" class="more" tabindex="-1" onclick="toggleWhoMenu(false, false); openAgentList()"
        ><i></i><span>看全部的 agent…</span></button></div>`;
  if (WHO_HTML === html) return;   // no change: keep the focus
  const at = MENU_OPEN ? [...el.querySelectorAll("#whomenu button")].indexOf(document.activeElement) : -1;
  keepFocus(el, () => { el.innerHTML = WHO_HTML = html; });
  const items = el.querySelectorAll("#whomenu button");   // the reason in the item with the focus can be new
  if (at >= 0 && !el.contains(document.activeElement)) items[Math.min(at, items.length - 1)].focus();
}

function toggleWhoMenu(open, focus = true){
  if (open === MENU_OPEN) return;
  MENU_OPEN = open; renderWhoBar();
  if (open){ loadPartner(); loadProjectAgents("?opened=1"); }   // a new agent, and who cannot chat now
  if (!focus) return;
  const menu = document.getElementById("whomenu");
  const to = open ? menu.querySelector("[aria-checked=true]") || menu.querySelector("button") : document.getElementById("whobtn");
  if (to) to.focus();
}

// Escape, the arrows, Home and End in the menu.
function whoMenuKey(ev){
  if (!MENU_OPEN) return;
  if (ev.key === "Escape"){ ev.preventDefault(); ev.stopPropagation(); return toggleWhoMenu(false); }
  if (ev.key === "Tab") return toggleWhoMenu(false, false);
  const items = [...document.querySelectorAll("#whomenu button")], at = items.indexOf(document.activeElement);
  const to = {ArrowDown: at + 1, ArrowUp: at - 1, Home: 0, End: items.length - 1}[ev.key];
  if (to === undefined || !items.length) return;
  ev.preventDefault();
  items[(to + items.length) % items.length].focus();
}

// Say why nobody took over, in the chat and in the settings.
function showPartnerNote(text){
  PARTNER_NOTE = text;
  renderWhoBar();
  if (SETTINGS_OPEN){ SET.projectNote = text; renderProjectAgents(); }
}

// Change the 聊天對象 and show its newest Session. agent: {app_id, name}, or {app_id, agent_id, name, in_space: true}
// for one that the project does not have. The text in the message box stays.
// It changes no page and nothing in agents.json. sayWhyNot(text, code): when nobody took over. Gives true when the chat talks to this agent now.
async function talkTo(agent, sayWhyNot = showPartnerNote){
  if (busy()) return false;
  MENU_OPEN = false;
  const r = await postJSON("/api/chat/partner", {app_id: agent.app_id, name: agent.name,
    ...(agent.in_space ? {in_space: true, agent_id: agent.agent_id, without_old: !!agent.without_old} : {})});
  PARTNER_NOTE = "";
  await loadPartner();
  if (r.status === 401) await loadStatus();
  if (!r.ok){ sayWhyNot(r.data.error || "換不了人。請再試一次。", r.data.code); return false; }
  renderWhoBar();
  readGoneAgain();   // the student can choose the same agent again
  if (SETTINGS_OPEN) closeSettings();
  await syncAgent();
  return true;
}

// Who the student can choose in place of the agent that does not work.
function otherAgents(){
  const picks = PARTNER.agents.map((agent, i) => isPartner(agent) || cannotChat(agent) ? "" :
    `<button type="button" onclick="talkTo(PARTNER.agents[${i}])"><b>${esc(agent.name)}</b>${numberOf(agent)}</button>`).join("");
  return `<div class="talkto">${picks}<button type="button" onclick="openAgentList()">看全部的 agent…</button></div>`;
}

// The agents changed, and maybe the one that was gone is there again, for example after 重新建立. Then the next
// syncAgent() asks the platform again, also when the App is the same.
function readGoneAgain(){
  if (PARTNER_GONE) SESSIONS_FOR = "";
}

// Read /api/status again. When the chat has another agent or App now (和它聊, another tab, a save, or a git pull),
// show the Sessions of that App.
// During a reply it does nothing: sendChat() calls it at the end.
async function syncAgent(){
  if (SENDING) return;
  await loadStatus();
  loadPartner();
  if (SENDING || !(isConfigured() || noApp() || NO_AGENT || LIST_ERROR) || agentKey() === SESSIONS_FOR) return;
  if (SET.testState !== "running") SET.testState = "idle";   // the last test was for another App
  onLoginChanged();
}
// The 聊天對象 is gone, or it has no App yet: after another Space in step 2, the student connects the agents one by one.
// Not the same as NO_AGENT: then there is no 對話清單 to read.
const noApp = () => isLoggedIn() && hasSpace() && !STATUS.app_id && !STATUS.no_agent;
// With no App the key has the name: the chat must say which agent has no App, also after a repair or another default.
const agentKey = () => isConfigured() || noApp()
  ? [sourceId(), STATUS.email, STATUS.space_id, STATUS.app_id || STATUS.agent].join("|") : "";

// Another computer, or the network address of this one: one clear text in place of the chat and the settings.
function showElsewhere(){
  SETTINGS_OPEN = false;
  document.body.classList.remove("settings-open");
  document.body.classList.add("elsewhere");
  const chip = document.getElementById("conn-chip");
  chip.disabled = true; chip.title = "";
  document.getElementById("elsewhere").innerHTML =
    `<p>只有開這個專案的電腦可以聊天。你可以看作品，也可以用舞台上的功能。</p>
     <p>如果這就是那台電腦，請改開 ${esc(LOCAL_URL)}。</p>`;
}

// ---------- settings inside the dock
function openSettings(){
  SETTINGS_OPEN = true;
  document.body.classList.add("settings-open");
  placePageHint();
  setDockClosed(false);
  syncConn();
  SOURCE_MSG = "";
  SET.find = ""; SET.talkAsks = null; SET.move = null; SET.selMsg = ""; SET.selDetails = null;
  startList();
  return refreshSettings(true);
}
function closeSettings(){
  SETTINGS_OPEN = GO_TO_LIST = false;
  document.body.classList.remove("settings-open");
  placePageHint();
  syncConn();
  if (isConfigured()) document.getElementById("dmsg").focus();
}

// ---------- re-login card
function renderRelogin(show){
  const el = document.getElementById("relogin");
  if (!show){ el.innerHTML = ""; return; }
  if (el.firstChild) return;   // already shown: keep what the student typed
  el.innerHTML = `<div class="relogin-card">
    <div class="t"><span class="dot relogin"></span>連線已中斷</div>
    <p>程式重新啟動過，或登入已過期。請再輸入 <b>${esc(STATUS.email)}</b> 的密碼。</p>
    <div class="row">
      <input type="password" id="rl-pass" placeholder="密碼" autocomplete="current-password"
        onkeydown="if(event.key==='Enter')doRelogin()">
      <button class="save" id="rl-btn" onclick="doRelogin()">登入</button>
      <a href="#" class="sublink" onclick="openSettings();return false">其他設定</a>
    </div>
    <div class="msgline err" id="rl-msg"></div></div>`;
}

async function doRelogin(){
  const pass = document.getElementById("rl-pass"), btn = document.getElementById("rl-btn");
  btn.disabled = true; btn.textContent = "登入中…";
  const r = await submitLogin(STATUS.base_url, STATUS.email, pass.value);
  pass.value = "";
  if (!r.ok){
    btn.disabled = false; btn.textContent = "登入";
    document.getElementById("rl-msg").textContent = r.data.error || "登入失敗。";
  }
}

// ---------- chat
function errorHint(code){
  if (code === "partner_gone") return otherAgents();
  if (code === "auth" || code === "config")
    return `${code === "config" && PARTNER.partner ? otherAgents() : ""}<br><a href="#" onclick="openSettings();return false">打開連線設定</a>`;
  if (code === "network" && sourceHas("login")) return `<br>請確認這台電腦連得到學校的伺服器。`;   // of PEAS, the error says it all
  return "";
}

// The agent 動態 line of a pending reply. Before any text, "思考中…" also counts the seconds.
function activityText(m){
  if (m.activity && m.activity.text) return esc(m.activity.text);   // a 我的工具, e.g. 正在使用：登記點心
  if (m.activity && m.activity.activity === "tool") return `使用工具：${esc(m.activity.tool || "")}`;
  return m.text ? "思考中&hellip;" : `思考中&hellip; ${Math.round((Date.now() - m.started) / 1000)}s`;
}

function renderChatLog(){
  if (LIST_ERROR) return `<div class="card error"><div class="r">${esc(LIST_ERROR)}</div>${errorHint("auth")}</div>`;
  if (NO_AGENT && !SENDING) return `<div class="empty">還沒有 agent。請 Coding Agent 幫你做一個，或打開「連線設定」建立一個。${errorHint("auth")}</div>`;
  if (!CHAT.length && isConfigured() && !isLinked())
    return `<div class="empty">${STATUS.link === "expired" ? "課堂金鑰不能用了，可能已經下課。上課時請重新連結" : "還沒連結 vans-mcp，所以 agent 還不能回答。請先連結"}：打開「連線設定」，在第 3 步按「連結」。${errorHint("auth")}</div>`;
  if (!CHAT.length)
    return `<div class="empty">和${STATUS && STATUS.agent ? `「${esc(STATUS.agent)}」` : " agent "}聊聊看</div>`;
  const card = (m, i) => {
    if (m.error) return `<div class="card error">${m.text ? `<div class="r">${esc(m.text)}</div><hr style="border:none;border-top:1px solid var(--line2);margin:8px 0">` : ""}
      <div class="r">${esc(m.error)}</div>${errorHint(m.code)}${detailsBox(m.details, m.open, `CHAT[${i}].open = this.open`)}</div>`;
    if (m.pending && !m.text) return `<div class="card"><div class="meta activity">${activityText(m)}</div></div>`;
    if (m.stopped) return `<div class="card">${m.text ? `<div class="r">${esc(m.text)}</div>` : ""}<div class="meta stopped">（已停止）</div></div>`;
    const line = m.pending && m.activity ? `<div class="meta activity">${activityText(m)}</div>` : "";
    return `<div class="card"><div class="r">${esc(m.text)}${m.pending && !m.activity ? '<span class="caret"></span>' : ""}</div>${line}</div>`;
  };
  return CHAT.map((m, i) => m.role === "note" ? `<div class="note">${esc(m.text)}</div>`
    : m.role === "user" ? `<div class="bubble">${imagesInChat(m.images)}${esc(m.text)}</div>`
    : (m.notices || []).map((one, n) => `<div class="note">${esc(one.notice)}${one.link ? ` <a href="${esc(one.link)}" target="_blank" rel="noopener noreferrer">打開連結頁</a>` : ""}${one.agent_window
      ? ` <button type="button" class="sessbtn" onclick="openAgentWindow('agent', CHAT[${i}].notices[${n}].agent_window)">看警告</button>` : ""}</div>`).join("") + card(m, i)).join("");
}

function syncChatLog(){
  const el = document.getElementById("messages");
  el.innerHTML = renderChatLog();
  forgetOldImages();
  el.scrollTop = el.scrollHeight;
}

// The id of one reply. /api/chat and its 停止 send the same id, so a 停止 stops only this reply,
// also when it comes before the backend starts the reply. Not crypto.randomUUID(): with --host 0.0.0.0
// the page can be on plain http, and there randomUUID does not exist.
function newReplyId(){
  return Date.now().toString(36) + Math.random().toString(36).slice(2);
}

// after_stop (docs/adr/0005): the last turn was stopped, so the agent answers only the new message.
// Stopped: the last agent reply has stopped, or the last message is a student message with no reply
// (a stopped turn after a reopened Session or F5). A failed reply has an agent entry with error: not stopped.
function lastTurnStopped(){
  const last = CHAT.findLast(m => m.role !== "note");
  return !!last && (last.role === "user" || !!last.stopped);
}

// Nobody can use this message now, and the student must not write it again. Its text and its 圖片 come before the new ones.
function giveBack(typed, images){
  const input = document.getElementById("dmsg");
  input.value = [typed, input.value].filter(Boolean).join(" ");
  giveImagesBack(images);
}

async function sendChat(){
  const input = document.getElementById("dmsg"), btn = document.getElementById("dsend");
  const typed = input.value.trim();
  if (!(typed || hasImages()) || busy() || imagesWait()) return;
  const images = takeImages(), text = typed || ONLY_IMAGES;
  input.value = ""; PARTNER_NOTE = "";
  const reply = {role: "agent", text: "", pending: true, started: Date.now()};
  const current = {id: newReplyId(), abort: new AbortController(), request: null, reply};
  const afterStop = lastTurnStopped(), oldImages = CHAT.some((m, i) => m.images && m.images.length && !m.notKept && !CHAT[i + 1]?.refused);
  SENDING = true; CURRENT_REPLY = current; syncSessions();   // the send button is now "■ 停止"
  CHAT.push({role: "user", text, images});
  CHAT.push(reply);
  syncChatLog();
  const ticker = setInterval(() => { if (reply.pending && !reply.text) syncChatLog(); }, 1000);
  let usedTool = false, refusedGone = false, goesBack;   // goesBack: the server knows more, for example if PEAS kept the message.
                                                         // undefined: the message did not get to the agent
  const app = chatAppId();   // who the student sees at the top
  await streamChat({message: text, reply_id: current.id, after_stop: afterStop, app_id: app, ...(images.length ? {images} : {}), ...(oldImages ? {old_images: true} : {})}, ev => {
    if (reply.stopped) return;
    if (ev.notice) (reply.notices ||= []).push(ev);
    if (ev.delta){ reply.text += ev.delta; reply.activity = null; }   // the line hides while text comes
    if (ev.activity) reply.activity = {activity: ev.activity, tool: ev.tool, text: ev.text};
    if (ev.activity === "tool") usedTool = true;
    if (ev.error){ reply.error = ev.error; reply.code = ev.code; reply.details = ev.details; goesBack = ev.goes_back; refusedGone = !!ev.refused_gone; CHAT.at(-2).notKept = !!ev.not_kept; }
    syncChatLog();
  }, current.abort.signal);
  clearInterval(ticker);
  reply.pending = false; reply.activity = null;
  const refused = CHAT.findIndex(m => m.refused);
  if (refused > 0 && (refusedGone || (reply.text || usedTool) && !reply.error)) CHAT.splice(refused - 1, 2);   // when the agent works, it is gone too
  const failed = !!reply.error;   // the next line is no failure: the agent has the message
  if (!reply.text && !reply.error && !reply.stopped) reply.error = "agent 沒有回覆文字。";
  if (reply.code === "partner_changed" || reply.code === "partner_gone"){   // nobody got the text, so it comes back
    CHAT.splice(-2);
    giveBack(typed, images);
    if (reply.code === "partner_changed") PARTNER_NOTE = reply.error;
    else {   // loadSessions() below asks the platform if the agent is really gone
      PARTNER_GONE = true; SESSIONS = []; CURRENT = null;
      CHAT.push({role: "agent", text: "", error: reply.error, code: reply.code, details: reply.details});
    }
  } else if (failed && !reply.stopped && (goesBack ?? (images.length > 0 && !reply.text && !usedTool))){
    CHAT.splice(-2, 1);   // the reason stays in the chat
    giveBack(typed, images);
  }
  syncChatLog();
  // After 停止, wait until the backend has the stop. Then the next message starts after it.
  if (current.request) await current.request;
  SENDING = false; CURRENT_REPLY = null; btn.disabled = false;
  if (PENDING_LOAD !== null){            // a login or an App change came during the reply
    const openNewest = PENDING_LOAD; PENDING_LOAD = null;
    await loadSessions(openNewest);
  } else if (!CURRENT) await loadSessions(false);   // the first message made a Session: list it
  else syncSessions();
  input.focus();
  checkStage();   // the agent may have changed stage/ just before the reply ended
  await syncAgent();   // shows the re-login card after an expired login, and follows a new agents.json
  if (reply.code === "auth") return;
  if (!reply.error && connState() !== "ok") checkPlatform(true);   // the agent answered: the chip can say 已連線
  else if (reply.code === "network") checkPlatform(true);   // the chip shows if the platform is gone
}

// 停止 (docs/adr/0005): stop the screen at once, then tell the backend to close the connection.
function stopChat(){
  if (!CURRENT_REPLY || CURRENT_REPLY.request) return;
  CURRENT_REPLY.abort.abort();   // first the browser's own fetch: the screen stops at once
  CURRENT_REPLY.reply.stopped = true;
  syncChatLog();
  CURRENT_REPLY.request = postJSON("/api/chat/stop", {reply_id: CURRENT_REPLY.id});
  syncSessions();
}

// ---------- 對話清單
let LOADING = false;       // the list or a Session is on its way from the platform
let PENDING_LOAD = null;   // a loadSessions() call that came while SENDING: run it after the reply
const busy = () => SENDING || LOADING;

function sessLabel(s){
  const d = new Date(s.updated * 1000), p = n => String(n).padStart(2, "0");
  return `${s.name} · ${d.getMonth() + 1}/${d.getDate()} ${p(d.getHours())}:${p(d.getMinutes())}`;
}

function syncSessions(){
  const pick = document.getElementById("sesspick");
  const opts = SESSIONS.map(s => `<option value="${esc(s.id)}">${esc(sessLabel(s))}</option>`);
  if (!CURRENT) opts.unshift(`<option value="">（新對話）</option>`);
  pick.innerHTML = opts.join("");
  pick.value = CURRENT || "";
  pick.disabled = busy() || !isConfigured() || PARTNER_GONE;
  const send = document.getElementById("dsend");   // while the agent replies, it is the 停止 button
  const stopped = !!LIST_ERROR || NO_AGENT || PARTNER_GONE || noApp();
  send.disabled = LOADING || ((stopped || imagesWait()) && !SENDING) || (SENDING && !!CURRENT_REPLY && !!CURRENT_REPLY.request);
  document.getElementById("dmsg").disabled = stopped;
  send.textContent = SENDING ? "■ 停止" : "送出";
  send.classList.toggle("stop", SENDING);
  document.getElementById("newchat").disabled = busy() || !CURRENT;
  const del = document.getElementById("delchat");
  del.disabled = busy() || !CURRENT;
  if (del.disabled) disarmDelete();
  syncImages(stopped); renderWhoBar(); syncTalkButtons(); syncSourceButtons();
}

function chatError(text, code = "agent", details = null){
  CHAT.push({role: "agent", text: "", error: text, code, details});
  syncChatLog();
}

// Forget the open Session: the next message makes a new one.
async function dropSession(){
  await postJSON("/api/session/new");
  CURRENT = null;
}

// Reads the 對話清單.
// openNewest true (start, F5, login, a new App choice, after a delete): open the newest Session.
// openNewest false (after the first message of a new chat): only learn the new Session's id and name.
async function loadSessions(openNewest){
  if (SENDING){ PENDING_LOAD = PENDING_LOAD || openNewest; return; }
  SESSIONS_FOR = agentKey(); PARTNER_GONE = false;
  loadPartner();
  if (!isConfigured() && !noApp()){ SESSIONS = []; CURRENT = null; syncSessions(); return; }
  LOADING = true; syncSessions();
  const r = await getJSON("/api/sessions");
  LOADING = false;
  if ([400, 403, 404].includes(r.status) && !LIST_ERROR){   // the 聊天對象 does not work: say why, use no other agent
    SESSIONS = []; CURRENT = null; PARTNER_GONE = r.data.code === "partner_gone";
    if (openNewest){ CHAT.length = 0; chatError(r.data.error, PARTNER_GONE ? "partner_gone" : "config", r.data.details); }   // else the failed reply already says it
    syncSessions(); return;
  }
  if (!r.ok){ if (r.status === 401) await loadStatus(); syncSessions(); return; }
  SESSIONS = r.data.sessions;
  if (openNewest){
    if (SESSIONS.length) return openSession(SESSIONS[0].id);
    CHAT.length = 0; syncChatLog();
    await dropSession();
  } else {
    const was = r.data.current || CURRENT;
    CURRENT = r.data.current;
    // deleted somewhere else, e.g. on the platform web page: start a new chat
    if (was && !SESSIONS.some(s => s.id === was)){
      await dropSession();
      CHAT.length = 0; syncChatLog();
    }
  }
  syncSessions();
}

async function openSession(id){
  if (busy()) return;
  LOADING = true; syncSessions();
  const r = await postJSON("/api/session/open", {session_id: id});
  LOADING = false;
  CHAT.length = 0;
  if (r.ok){
    CURRENT = id;
    for (const m of r.data.messages) CHAT.push({role: m.role, text: m.text, images: m.images});
    if (r.data.notice) CHAT.push({role: "note", text: r.data.notice, refused: true});
    syncChatLog();
  } else {
    if (r.status === 401) await loadStatus();
    await dropSession();
    chatError(r.data.error || "讀不到這個對話。", "agent", r.data.details);
  }
  syncSessions();
}

async function newChat(){
  if (busy()) return;
  await dropSession();
  CHAT.length = 0;
  syncChatLog(); syncSessions();
  document.getElementById("dmsg").focus();
}

// Delete takes two clicks: the platform cannot bring a deleted Session back.
let DEL_TIMER = null;
function disarmDelete(){
  clearTimeout(DEL_TIMER); DEL_TIMER = null;
  const del = document.getElementById("delchat");
  del.classList.remove("armed"); del.textContent = "刪除";
}
async function deleteChat(){
  const del = document.getElementById("delchat");
  if (busy() || !CURRENT) return;
  if (!DEL_TIMER){
    del.classList.add("armed"); del.textContent = "再按一次：永久刪除";
    DEL_TIMER = setTimeout(disarmDelete, 4000);
    return;
  }
  LOADING = true; syncSessions();   // with 圖片 it can take a while: nobody writes into this Session now
  del.textContent = "刪除中…";
  const r = await postJSON("/api/session/delete", {session_id: CURRENT});
  LOADING = false; syncSessions(); disarmDelete();
  if (!r.ok) return chatError(r.data.error || "刪除失敗。", "agent", r.data.details);
  await loadSessions(true);
  if (r.data.notice){ CHAT.push({role: "note", text: r.data.notice}); syncChatLog(); }
}

function setDockClosed(v){
  document.body.classList.toggle("dock-closed", v);
  localStorage.setItem("dockClosed", v ? "1" : "0");
}

function wireDock(){
  document.getElementById("dsend").onclick = () => SENDING ? stopChat() : sendChat();
  // Enter sends; an Enter that only confirms an IME word (注音、倉頡) does not.
  // While the agent replies, Enter does nothing: the student can type the next message, but not send it.
  document.getElementById("dmsg").onkeydown = ev => {
    if (ev.key === "Enter" && !ev.isComposing && !SENDING) sendChat();
  };
  wireImages();   // chat-images.js
  document.getElementById("newchat").onclick = newChat;
  document.getElementById("delchat").onclick = deleteChat;
  document.getElementById("sesspick").onchange = e => { if (e.target.value) openSession(e.target.value); };
  document.getElementById("whobar").onkeydown = whoMenuKey;
  document.addEventListener("pointerdown", ev => { if (!ev.target.closest("#whobar")) toggleWhoMenu(false, false); });
  document.getElementById("conn-chip").onclick = () => SETTINGS_OPEN ? closeSettings() : openSettings();
  document.getElementById("settings-back").onclick = closeSettings;
  document.addEventListener("keydown", e => {
    // Esc closes the settings, but not while the student types in a field
    if (e.key !== "Escape" || !SETTINGS_OPEN) return;
    if (e.target.closest && e.target.closest("input, select, textarea")) return;
    closeSettings();
  });
  document.getElementById("dock-close").onclick = () => setDockClosed(true);
  document.getElementById("dock-reopen").onclick = () => setDockClosed(false);
  setDockClosed(localStorage.getItem("dockClosed") === "1");
  syncChatLog();
}
