// Shared helpers. Classic script: every file shares one global scope.

let STATUS = null;   // last /api/status answer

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
  if (r.ok){ STATUS = r.data; syncConn(); }   // syncConn is in dock.js (runs after load)
  return STATUS;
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
  // The body arrives as text pieces. A blank line ends an SSE event; keep the unfinished tail.
  const pieces = res.body.pipeThrough(new TextDecoderStream()).getReader();
  let pending = "";
  try {
    while (true){
      const {value: piece, done} = await pieces.read();
      if (done) break;
      const events = (pending + piece).split("\n\n");
      pending = events.pop();
      events.forEach(ev => emitSseData(ev, onEvent));
    }
  } catch(e){
    onEvent({error: "串流中斷：" + e, code: "network"});
  }
}

// One SSE event: pass the JSON of its "data:" line on. Other lines and bad JSON are skipped.
function emitSseData(ev, onEvent){
  const data = ev.split("\n").find(l => l.startsWith("data:"));
  if (!data) return;
  let obj;
  try { obj = JSON.parse(data.slice("data:".length)); } catch(e){ return; }
  onEvent(obj);
}
