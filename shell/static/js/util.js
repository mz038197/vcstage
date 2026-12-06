// Shared helpers. Classic script, shared global scope (pattern from Waku, MIT).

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
  const reader = res.body.getReader(), dec = new TextDecoder();
  let buf = "";
  for (;;){
    let chunk;
    try { chunk = await reader.read(); }
    catch(e){ onEvent({error: "串流中斷：" + e, code: "network"}); return; }
    if (chunk.done) break;
    buf += dec.decode(chunk.value, {stream: true});
    let i;
    while ((i = buf.indexOf("\n\n")) >= 0){
      const line = buf.slice(0, i); buf = buf.slice(i + 2);
      if (!line.startsWith("data:")) continue;
      try { onEvent(JSON.parse(line.slice(5).trim())); } catch(e){}
    }
  }
}

async function copyText(text, btn){
  try { await navigator.clipboard.writeText(text); }
  catch(e){   // not a secure context (for example a LAN IP): use the old way
    const t = document.createElement("textarea");
    t.value = text; document.body.appendChild(t); t.select();
    document.execCommand("copy"); t.remove();
  }
  if (btn){ const old = btn.textContent; btn.textContent = "已複製"; setTimeout(() => btn.textContent = old, 1500); }
}
