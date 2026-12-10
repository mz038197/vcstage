// Chat dock (right column): the Session list, the chat log and the message box.
// The dock holds everything about the agent:
//   - the chat: one Agent Builder Session per conversation. The platform keeps every
//     Session and its 對話記錄 (docs/adr/0002); the backend keeps only the current id.
//     The 對話清單 lists them; "新對話" drops the id so the next message makes a new one.
//   - the connection chip in the header, which opens the agent settings in the dock.
//   - the re-login card: after a restart only the password is gone, so the student
//     types it here instead of going through the settings again.

const CHAT = [];   // {role:"user", text} | {role:"agent", text, pending, activity, stopped, error, code}
                  // activity: the newest agent 動態 of a pending reply ({activity, tool}), or null.
                  // It is only on the screen: it is not saved, and it goes away when the reply ends.
                  // stopped: the student clicked 停止. "（已停止）" is only on the screen (docs/adr/0005).
let SENDING = false;
let CURRENT_REPLY = null;  // while SENDING: {id, abort: AbortController, request: the POST /api/chat/stop or null, reply}
let SESSIONS = [];        // the 對話清單: [{id, name, updated}], newest first
let CURRENT = null;       // the open Session id; null = no Session yet: the next message makes one
let SETTINGS_OPEN = false;

// ---------- 連線狀態
// "ok": the platform and the chosen App answered (/api/connection). "checking": no answer yet.
// "unreachable": the platform did not answer. "agent": the App's agent failed its health check,
// or the App is gone. "unknown": the App's health check gave no clear answer; chat may still work.
// "relogin": everything is set, only the password is gone (or the token expired).
// "setup": first run, or Space/App not chosen yet. "offline": the local program did not answer.
const PLATFORM_CONN = {ok: "ok", unreachable: "unreachable", agent_broken: "agent", app_missing: "agent", unknown: "unknown"};
function connState(){
  if (!STATUS) return "offline";
  if (isConfigured()) return PLATFORM_CONN[PLATFORM] || "checking";
  if (!STATUS.logged_in && STATUS.email && STATUS.space_id && STATUS.app_id) return "relogin";
  return "setup";
}
const CONN_TEXT = {ok: "已連線", checking: "檢查連線中…", unreachable: "連不到 Agent Builder",
                   agent: "agent 有問題", unknown: "無法確認 agent", relogin: "需要登入",
                   setup: "尚未設定", offline: "連不到本機程式"};

// loadStatus() calls this after every STATUS change; the dock calls it when its view changes.
function syncConn(){
  const s = connState();
  for (const id of ["conn-dot", "conn-dot2"]) document.getElementById(id).className = "dot " + s;
  document.getElementById("conn-dot2").title = CONN_TEXT[s];
  document.getElementById("conn-text").textContent = CONN_TEXT[s];
  document.getElementById("dock-title").textContent = SETTINGS_OPEN ? "Agent 設定" : "Remote Agent";
  const needsLogin = s === "relogin" && !SETTINGS_OPEN;
  document.body.classList.toggle("needs-login", needsLogin);
  renderRelogin(needsLogin);
}

// ---------- settings inside the dock
function openSettings(){
  SETTINGS_OPEN = true;
  document.body.classList.add("settings-open");
  setDockClosed(false);
  syncConn();
  refreshSettings();
}
function closeSettings(){
  SETTINGS_OPEN = false;
  document.body.classList.remove("settings-open");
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
  if (code === "auth" || code === "config")
    return `<br><a href="#" onclick="openSettings();return false">打開 Agent 設定</a>`;
  if (code === "network") return `<br>請確認這台電腦連得到學校的伺服器。`;
  return "";
}

// The agent 動態 line of a pending reply. Before any text, "思考中…" also counts the seconds.
function activityText(m){
  if (m.activity && m.activity.activity === "tool") return `使用工具：${esc(m.activity.tool || "")}`;
  return m.text ? "思考中&hellip;" : `思考中&hellip; ${Math.round((Date.now() - m.started) / 1000)}s`;
}

function renderChatLog(){
  if (!CHAT.length)
    return `<div class="empty">在這裡和你在 Agent Builder 做的 agent 對話。它改了 <code>stage/</code> 裡的檔案，中間的舞台會自動更新。</div>`;
  return CHAT.map(m => {
    if (m.role === "user") return `<div class="bubble">${esc(m.text)}</div>`;
    if (m.error) return `<div class="card error">${m.text ? `<div class="r">${esc(m.text)}</div><hr style="border:none;border-top:1px solid var(--line2);margin:8px 0">` : ""}
      <div class="r">${esc(m.error)}</div>${errorHint(m.code)}</div>`;
    if (m.pending && !m.text) return `<div class="card"><div class="meta activity">${activityText(m)}</div></div>`;
    if (m.stopped) return `<div class="card">${m.text ? `<div class="r">${esc(m.text)}</div>` : ""}<div class="meta stopped">（已停止）</div></div>`;
    const line = m.pending && m.activity ? `<div class="meta activity">${activityText(m)}</div>` : "";
    return `<div class="card"><div class="r">${esc(m.text)}${m.pending && !m.activity ? '<span class="caret"></span>' : ""}</div>${line}</div>`;
  }).join("");
}

function syncChatLog(){
  const el = document.getElementById("messages");
  el.innerHTML = renderChatLog();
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
  const last = CHAT[CHAT.length - 1];
  return !!last && (last.role === "user" || !!last.stopped);
}

async function sendChat(){
  const input = document.getElementById("dmsg"), btn = document.getElementById("dsend");
  const text = input.value.trim();
  if (!text || busy()) return;
  input.value = "";
  const reply = {role: "agent", text: "", pending: true, started: Date.now()};
  const current = {id: newReplyId(), abort: new AbortController(), request: null, reply};
  const afterStop = lastTurnStopped();
  SENDING = true; CURRENT_REPLY = current; syncSessions();   // the send button is now "■ 停止"
  CHAT.push({role: "user", text});
  CHAT.push(reply);
  syncChatLog();
  const ticker = setInterval(() => { if (reply.pending && !reply.text) syncChatLog(); }, 1000);
  await streamChat({message: text, reply_id: current.id, after_stop: afterStop}, ev => {
    if (reply.stopped) return;
    if (ev.delta){ reply.text += ev.delta; reply.activity = null; }   // the line hides while text comes
    if (ev.activity) reply.activity = {activity: ev.activity, tool: ev.tool};
    if (ev.error){ reply.error = ev.error; reply.code = ev.code; }
    syncChatLog();
  }, current.abort.signal);
  clearInterval(ticker);
  reply.pending = false; reply.activity = null;
  if (!reply.text && !reply.error && !reply.stopped) reply.error = "agent 沒有回覆文字。";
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
  if (reply.code === "auth") await loadStatus();   // shows the re-login card
  else if (!reply.error && connState() !== "ok") checkPlatform(true);   // the agent answered: the chip can say 已連線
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
  pick.disabled = busy() || !isConfigured();
  const send = document.getElementById("dsend");   // while the agent replies, it is the 停止 button
  send.disabled = LOADING || (SENDING && !!CURRENT_REPLY && !!CURRENT_REPLY.request);
  send.textContent = SENDING ? "■ 停止" : "送出";
  send.classList.toggle("stop", SENDING);
  document.getElementById("newchat").disabled = busy() || !CURRENT;
  const del = document.getElementById("delchat");
  del.disabled = busy() || !CURRENT;
  if (del.disabled) disarmDelete();
}

function chatError(text){
  CHAT.push({role: "agent", text: "", error: text, code: "agent"});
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
  if (!isConfigured()){ SESSIONS = []; CURRENT = null; syncSessions(); return; }
  LOADING = true; syncSessions();
  const r = await getJSON("/api/sessions");
  LOADING = false;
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
    for (const m of r.data.messages) CHAT.push({role: m.role, text: m.text});
    syncChatLog();
  } else {
    if (r.status === 401) await loadStatus();
    await dropSession();
    chatError(r.data.error || "讀不到這個對話。");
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
  disarmDelete();
  const r = await postJSON("/api/session/delete", {session_id: CURRENT});
  if (!r.ok) return chatError(r.data.error || "刪除失敗。");
  await loadSessions(true);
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
  document.getElementById("newchat").onclick = newChat;
  document.getElementById("delchat").onclick = deleteChat;
  document.getElementById("sesspick").onchange = e => { if (e.target.value) openSession(e.target.value); };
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
