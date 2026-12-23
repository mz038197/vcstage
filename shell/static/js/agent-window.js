// The 確認視窗 on top of VCStage (docs/adr/0010, docs/design/make-agent.md, section 4.4): a frame of its own port.
// The window makes and changes the agent. This file only opens and closes it, and shows the result in the list and in
// the chat.

let AGENT_WINDOW = null;             // the open frame; null = closed
const WINDOW_OPEN = "agent-window";  // in sessionStorage: the address of the open window, for F5
const WINDOW_PRESSED = "agent-window-pressed";   // the same address, after a press in this tab

let WINDOW_OPENER = "";              // the id of the button that opened it, for the focus after it closes

const makeAgent = () => openAgentWindow("create");   // ＋ 建立 agent

// what: the "do" of a button from the backend (project_agents_list.BUTTONS). The backend decides what the window shows.
// more: {name, agent_id, want} for connect, and the name for create (agent_work.Asked). page: 1 from a hint (page-hint.js).
// Read the address first: after a restart of VCStage the window has another port.
async function openAgentWindow(what, file, more = {}){
  WINDOW_OPENER = document.activeElement?.id || "";
  const r = await getJSON("/api/project-agents");
  if (AGENT_WINDOW) return;
  if (r.ok && r.data.window.url) return showAgentWindow(windowAddress(r.data.window.url, what, file, more));
  if (r.ok) SET.window = r.data.window;
  else SET.projectNote = r.data.error || "打不開視窗。請再試一次。";
  renderProjectAgents();
}

const windowAddress = (url, what, file, more) => `${url}#do=${encodeURIComponent(what)}${
  file ? "&file=" + encodeURIComponent(file) : ""}${
  Object.entries(more).filter(([, value]) => value !== null && value !== undefined).map(([key, value]) => `&${key}=${encodeURIComponent(value)}`).join("")}${STATUS && STATUS.mock ? "&mock=1" : ""}`;

function showAgentWindow(url){
  rememberRows();
  const frame = document.createElement("iframe");
  Object.assign(frame, {id: "agent-window", title: "agent 的視窗", allow: "clipboard-write", src: url});
  frame.onload = () => frame.focus();   // the window chooses the field
  for (const one of document.body.children) one.inert = true;   // nothing behind the window works
  document.body.append(frame);
  AGENT_WINDOW = frame;
  AGENT_REQUEST = sessionStorage.getItem(WINDOW_PRESSED) === url ? null
    : Number(new URLSearchParams(new URL(url).hash.slice(1)).get("agent")) || null;
  sessionStorage.setItem(WINDOW_OPEN, url);
}

function closeAgentWindow(){
  AGENT_WINDOW.remove();
  AGENT_WINDOW = null;
  sessionStorage.removeItem(WINDOW_OPEN);
  sessionStorage.removeItem(WINDOW_PRESSED);
  for (const one of document.body.children) one.inert = false;
  (document.getElementById(WINDOW_OPENER) || document.getElementById("make-agent"))?.focus();
  goToRow();   // the agent that the student just made
  AGENT_REQUEST = null;
  readAgentRequest();   // one can wait until this window is closed
}

// 去第 3 步 in the window: the tool of this MCP server is the next thing. After F5 the 連線設定 can be closed.
async function goToStep3(id){
  closeAgentWindow();
  if (!SETTINGS_OPEN) await openSettings();
  document.getElementById("set-3")?.scrollIntoView({block: "start"});
  const row = document.getElementById(`light-mcp-${id}`)?.closest("li");
  (row?.querySelector(".authgo") || row?.querySelector(".light"))?.focus({preventScroll: true});
}

// ---------- the Coding Agent asks for a window (design, section 5.3). It only opens: the student presses in it.
let AGENT_REQUEST = null;     // the number of the request in the open window. null after the press: then this tab shows the result
const REQUESTS_SEEN = new Set();   // the addresses that this tab opened already
let REQUEST_READ = 0;         // only the newest read counts
let LAST_KEY = 0;             // when the student typed last, in VCStage or in the page on the stage
const TYPING_MS = 3000;
const noteKey = () => { LAST_KEY = Date.now(); };
document.addEventListener("keydown", noteKey, true);
document.addEventListener("compositionupdate", noteKey, true);

function noteKeysOfStage(){
  const page = document.getElementById("stage").contentDocument;   // the same origin
  page?.addEventListener("keydown", noteKey, true);
  page?.addEventListener("compositionupdate", noteKey, true);
}

async function readAgentRequest(){
  if (LOCAL_URL || !STATUS) return;
  const read = ++REQUEST_READ, r = await getJSON("/api/project-agents");
  if (!r.ok || read !== REQUEST_READ) return;
  const asked = r.data.request, {url} = r.data.window;
  if (AGENT_WINDOW){   // the student chose in another tab. A window of the student never closes here
    if (asked && asked.number === AGENT_REQUEST && ["answered", "cancelled"].includes(asked.state)) closeAgentWindow();
    return;
  }
  if (!asked || asked.state !== "waiting" || !url) return;
  const address = windowAddress(url, asked.do, asked.file,
    {name: asked.name, agent_id: asked.agent_id, want: asked.want, agent: asked.number});
  if (REQUESTS_SEEN.has(address)) return;
  if (Date.now() - LAST_KEY < TYPING_MS) return setTimeout(readAgentRequest, 1000);   // the next key must not press a button
  REQUESTS_SEEN.add(address);
  WINDOW_OPENER = document.activeElement?.id || "";
  showAgentWindow(address);
}

// F5 while the window is open: open it again. Not after a restart of VCStage: then the window knows nothing any more.
async function reopenAgentWindow(){
  const url = sessionStorage.getItem(WINDOW_OPEN);
  if (!url) return readAgentRequest();
  const r = await getJSON("/api/project-agents");
  if (r.ok && r.data.window.url && url.startsWith(r.data.window.url)) showAgentWindow(url);
  else {
    sessionStorage.removeItem(WINDOW_OPEN);
    readAgentRequest();
  }
}

// An answer came: the list, and the first 聊天對象 can be new.
async function agentsChanged(){
  WORK_DONE = true;
  loadPageHint(true);
  readGoneAgain();
  await syncAgent();
  if (SETTINGS_OPEN) await refreshSettings();
}

// 和它聊 in the window. Nothing else changes who the chat talks to.
// During a reply it waits, and says so: nobody can take over in the middle of a reply.
async function chatWithMadeAgent(){
  const r = await getJSON("/api/project-agents"), made = r.ok && r.data.window.made;
  if (!made) return showPartnerNote(r.data.error || "換不了人。請再試一次。");
  NEXT_PARTNER = made.name;
  renderWhoBar(); syncTalkButtons();
  while (busy()) await new Promise(done => setTimeout(done, 50));   // a reply, or the 對話清單 is on its way
  NEXT_PARTNER = "";
  await talkTo(made);
}

window.addEventListener("message", event => {
  if (!AGENT_WINDOW || event.source !== AGENT_WINDOW.contentWindow
      || event.origin !== new URL(AGENT_WINDOW.src).origin) return;
  if (event.data === "agent-window:pressed"){ AGENT_REQUEST = null; sessionStorage.setItem(WINDOW_PRESSED, AGENT_WINDOW.src); }
  if (String(event.data).startsWith("agent-window:now#")){   // the student can go from one window to another. F5 opens the last one
    const url = AGENT_WINDOW.src.split("#")[0] + event.data.slice("agent-window:now".length);
    if (url !== sessionStorage.getItem(WINDOW_OPEN)){
      sessionStorage.setItem(WINDOW_OPEN, url);
      sessionStorage.removeItem(WINDOW_PRESSED);
    }
  }
  if (event.data === "agent-window:done") agentsChanged();
  // The window looked at the health of its agent. VCStage knows the result, so the row, its button and the title follow.
  if (event.data === "agent-window:checked" && SETTINGS_OPEN) loadProjectAgents();
  if (event.data === "agent-window:close") closeAgentWindow();
  if (String(event.data).startsWith("agent-window:step3#")) goToStep3(Number(event.data.split("#")[1]));
  if (event.data === "agent-window:chat"){ closeAgentWindow(); chatWithMadeAgent(); }
});
