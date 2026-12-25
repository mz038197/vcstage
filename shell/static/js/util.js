// Shared helpers. Classic script: every file shares one global scope.

let STATUS = null;   // last /api/status answer
let LOCAL_URL = "";   // the address that can use the agent; empty when this page can use it (docs/adr/0007)
let PLATFORM = null;   // the platform part of the 連線狀態: last /api/connection answer for PLATFORM_KEY; null = not checked yet
let PLATFORM_KEY = "";
let PLATFORM_AT = 0;
let PLATFORM_BUSY = false;
const PLATFORM_EVERY_MS = 60000;   // each check runs the App health check on the platform: keep it rare

// The agent 來源 (docs/adr/0014). The backend says what each source has, so the screen asks for a part and not for a name:
// login, space, agent_list, tool_links, router_link (FEATURES in shell/agent_source.py).
const sourceId = () => STATUS && STATUS.source ? STATUS.source.id : "agent_builder";
const sourceHas = part => !STATUS || !STATUS.source || STATUS.source.features.includes(part);
// The student can use the agents of this source: logged in, when it has a login.
const isLoggedIn = () => !!STATUS && (!!STATUS.logged_in || !sourceHas("login"));
const hasSpace = () => !!STATUS && (!!STATUS.space_id || !sourceHas("space"));
// PEAS needs the key of 連結 (docs/adr/0014). STATUS.link: ok | none | expired, or nothing when no key is necessary.
const isLinked = () => !STATUS || !STATUS.link || STATUS.link === "ok";
// Who the student sees at the top of the chat, for /api/chat: the App, or a text for a source without a Space.
const chatAppId = () => !STATUS || !STATUS.app_id ? null : sourceHas("space") ? Number(STATUS.app_id) : STATUS.app_id;

function esc(s){
  return String(s ?? "").replace(/[&<>"']/g, c =>
    ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
}

// The light of each Agent 狀態 and its words (shell/agent_state.py), for the list of step 2 and the window of an agent.
const AGENT_LIGHTS = {ok: ["good lit", "正常"], failed: ["red", "失敗"], not_ready: ["gray", "還沒好"]};

// 詳細內容 of a platform error, closed at first (docs/design/make-agent.md, section 8.1). The backend took the
// secrets out. d: {step, status, error_type, platform_says}, or nothing. open and onToggle keep it open after a new render.
function detailsBox(d, open, onToggle){
  if (!d) return "";
  const lines = [["步驟", d.step], ["狀態碼", d.status === null ? (d.error_type ? "" : "沒有回答") : d.status],
                 ["錯誤種類", d.error_type], ["平台的文字", d.platform_says]].filter(([, text]) => text);
  return `<details class="platform-details" ${open ? "open" : ""} ontoggle="${esc(onToggle)}"><summary>詳細內容</summary>
    <dl>${lines.map(([name, text]) => `<dt>${name}</dt><dd>${esc(text)}</dd>`).join("")}</dl></details>`;
}

// Returns {ok, status, data}. A network error gives status 0.
async function api(method, url, body){
  try {
    const res = await fetch(url, {method, headers: body ? {"Content-Type":"application/json"} : {},
      body: body ? JSON.stringify(body) : undefined});
    let data = {};
    try { data = await res.json(); } catch(e){}
    return {ok: res.ok, status: res.status, data};
  } catch(e){
    return {ok: false, status: 0, data: {error: "連不到本機程式，請確認終端機裡的程式還在執行。"}};
  }
}
const getJSON = url => api("GET", url);
const postJSON = (url, body) => api("POST", url, body || {});

async function loadStatus(){
  const r = await getJSON("/api/status");
  if (r.ok) STATUS = r.data;
  else if (r.status === 0) STATUS = null;   // the local program stopped
  else if (r.data.code === "not_this_computer"){ STATUS = null; LOCAL_URL = r.data.url; }
  syncConn();   // syncConn is in dock.js (runs after load)
  checkPlatform();
  return STATUS;
}

// /api/status only reads memory. This asks the platform and the chosen App, in the background.
// It runs again when the login or the App changes, and when the last check is old.
async function checkPlatform(force){
  if (!isConfigured()){ PLATFORM = null; PLATFORM_KEY = ""; return; }
  const key = [sourceId(), STATUS.base_url, STATUS.email, STATUS.space_id, STATUS.app_id, STATUS.link].join("|");
  if (key !== PLATFORM_KEY){ PLATFORM = null; PLATFORM_KEY = key; syncConn(); }
  else if (!force && Date.now() - PLATFORM_AT < PLATFORM_EVERY_MS) return;
  if (PLATFORM_BUSY) return;
  PLATFORM_BUSY = true;
  const r = await getJSON("/api/connection");
  PLATFORM_BUSY = false; PLATFORM_AT = Date.now();
  if (r.status === 0){ STATUS = null; syncConn(); return; }
  if (key !== PLATFORM_KEY) return checkPlatform(true);   // the login or the App changed during the check
  PLATFORM = r.ok ? r.data.state : "unknown";
  // "relogin": the server forgot the login. "setup": the local program restarted and has no login. "no_agent": agents.json changed.
  // "unlinked": the router does not accept the key any more.
  // Read /api/status again, so the chip and the re-login card show the new state.
  if (["relogin", "setup", "no_agent", "unlinked"].includes(PLATFORM)){ PLATFORM = null; return loadStatus(); }
  syncConn();
}

// POST a JSON body and read the "data: {...}" SSE reply. Calls onEvent(obj) for each event.
// signal (optional): an AbortSignal. An abort (停止) is a normal end: no error event.
async function streamChat(body, onEvent, signal){
  let res;
  try {
    res = await fetch("/api/chat", {method:"POST", headers:{"Content-Type":"application/json"},
      body: JSON.stringify(body), signal});
  } catch(e){
    if (e.name === "AbortError") return;
    onEvent({error: "連不到本機程式，請確認終端機裡的程式還在執行。", code: "network"});
    return;
  }
  if (!res.ok){
    onEvent({error: `本機程式回覆了錯誤（HTTP ${res.status}）。`, code: "agent"});
    return;
  }
  // The body arrives as text pieces. A blank line ends an SSE event; keep the unfinished tail.
  const pieces = res.body.pipeThrough(new TextDecoderStream()).getReader();
  let pending = "";
  while (true){
    let step;
    try { step = await pieces.read(); }   // only the read can fail as a network error
    catch(e){
      if (e.name !== "AbortError") onEvent({error: "串流中斷：" + e, code: "network"});
      return;
    }
    if (signal && signal.aborted) return;   // 停止: drop the pieces that already came
    if (step.done) break;
    const events = (pending + step.value).replace(/\r\n/g, "\n").split("\n\n");
    pending = events.pop();
    events.forEach(ev => emitSseData(ev, onEvent));
  }
  if (pending.trim()) emitSseData(pending, onEvent);   // a last event with no blank line after it
}

// One SSE event: pass the JSON of its first "data:" line on. Other lines and bad JSON are skipped.
function emitSseData(ev, onEvent){
  const data = ev.split("\n").find(l => l.startsWith("data:"));
  if (!data) return;
  let obj;
  try { obj = JSON.parse(data.slice("data:".length)); } catch(e){ return; }
  onEvent(obj);
}
