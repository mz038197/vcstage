// Shared helpers. Classic script: every file shares one global scope.

let STATUS = null;   // last /api/status answer
let REMOTE = null;   // last /api/connection answer for REMOTE_KEY; null = not checked yet
let REMOTE_KEY = "";
let REMOTE_AT = 0;
let REMOTE_BUSY = false;
const REMOTE_EVERY_MS = 30000;

function esc(s){
  return String(s ?? "").replace(/[&<>"']/g, c =>
    ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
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
  syncConn();   // syncConn is in dock.js (runs after load)
  checkRemote();
  return STATUS;
}

// /api/status only reads memory. This asks the platform and the chosen App, in the background.
// It runs again when the login or the App changes, and when the last check is old.
async function checkRemote(force){
  if (!isConfigured()){ REMOTE = null; REMOTE_KEY = ""; return; }
  const key = [STATUS.base_url, STATUS.email, STATUS.space_id, STATUS.app_id].join("|");
  if (key !== REMOTE_KEY){ REMOTE = null; REMOTE_KEY = key; syncConn(); }
  else if (!force && Date.now() - REMOTE_AT < REMOTE_EVERY_MS) return;
  if (REMOTE_BUSY) return;
  REMOTE_BUSY = true;
  const r = await getJSON("/api/connection");
  REMOTE_BUSY = false; REMOTE_AT = Date.now();
  if (r.status === 0){ STATUS = null; syncConn(); return; }
  if (key !== REMOTE_KEY) return checkRemote(true);   // the login or the App changed during the check
  REMOTE = r.ok ? r.data.state : "unknown";
  if (REMOTE === "relogin") return loadStatus();   // the server forgot the login: show the re-login card
  syncConn();
}

// POST a JSON body and read the "data: {...}" SSE reply. Calls onEvent(obj) for each event.
async function streamChat(body, onEvent){
  let res;
  try {
    res = await fetch("/api/chat", {method:"POST", headers:{"Content-Type":"application/json"},
      body: JSON.stringify(body)});
  } catch(e){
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
    catch(e){ onEvent({error: "串流中斷：" + e, code: "network"}); return; }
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
