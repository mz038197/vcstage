// Chat dock (right column). Look and flow adapted from Waku's dock (MIT).
// One Agent Builder Session per conversation. The backend keeps the Session id;
// "新對話" drops it so the next message makes a new one.

const CHAT = [];   // {role:"user", text} | {role:"agent", text, pending, error, code}
let SENDING = false;

function errorHint(code){
  if (code === "auth") return `<br><a href="#settings">到「設定」重新登入</a>`;
  if (code === "config") return `<br><a href="#settings">到「設定」完成設定</a>`;
  if (code === "network") return `<br>請確認這台電腦連得到學校的伺服器。`;
  return "";
}

function renderChatLog(){
  if (!CHAT.length)
    return `<div class="empty">在這裡和你在 Agent Builder 做的 agent 對話。它改了 <code>stage/</code> 裡的檔案，中間的舞台會自動更新。</div>`;
  return CHAT.map(m => {
    if (m.role === "user") return `<div class="bubble">${esc(m.text)}</div>`;
    if (m.error) return `<div class="card error">${m.text ? `<div class="r">${esc(m.text)}</div><hr style="border:none;border-top:1px solid var(--line2);margin:8px 0">` : ""}
      <div class="r">${esc(m.error)}</div>${errorHint(m.code)}</div>`;
    if (m.pending && !m.text) return `<div class="card"><div class="meta">等待回覆&hellip; ${Math.round((Date.now() - m.started) / 1000)}s</div></div>`;
    return `<div class="card"><div class="r">${esc(m.text)}${m.pending ? '<span class="caret"></span>' : ""}</div></div>`;
  }).join("");
}

function syncChatLog(){
  const el = document.getElementById("docklog");
  el.innerHTML = renderChatLog();
  el.scrollTop = el.scrollHeight;
}

async function sendChat(){
  const input = document.getElementById("dmsg"), btn = document.getElementById("dsend");
  const text = input.value.trim();
  if (!text || SENDING) return;
  input.value = "";
  SENDING = true; btn.disabled = true;
  CHAT.push({role: "user", text});
  const reply = {role: "agent", text: "", pending: true, started: Date.now()};
  CHAT.push(reply);
  syncChatLog();
  const ticker = setInterval(() => { if (reply.pending && !reply.text) syncChatLog(); }, 1000);
  await streamChat({message: text}, ev => {
    if (ev.delta) reply.text += ev.delta;
    if (ev.error){ reply.error = ev.error; reply.code = ev.code; }
    syncChatLog();
  });
  clearInterval(ticker);
  reply.pending = false;
  if (!reply.text && !reply.error) reply.error = "agent 沒有回覆文字。";
  syncChatLog();
  SENDING = false; btn.disabled = false;
  input.focus();
  reloadStage();   // backup: the file watcher should already have done it
  if (reply.code === "auth"){ await loadStatus(); syncSettingsBadge(); }
}

async function newChat(){
  if (SENDING) return;
  await postJSON("/api/session/new");
  CHAT.length = 0;
  syncChatLog();
  document.getElementById("dmsg").focus();
}

function wireDock(){
  const b = document.getElementById("dsend"), i = document.getElementById("dmsg");
  b.onclick = sendChat;
  i.onkeydown = e => { if (e.key === "Enter" && !e.isComposing) sendChat(); };
  document.getElementById("newchat").onclick = newChat;
  const setClosed = v => { document.body.classList.toggle("dock-closed", v); localStorage.setItem("dockClosed", v ? "1" : "0"); };
  document.getElementById("dock-close").onclick = () => setClosed(true);
  document.getElementById("dock-reopen").onclick = () => setClosed(false);
  setClosed(localStorage.getItem("dockClosed") === "1");
  syncChatLog();
}
