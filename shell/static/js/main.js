// Routing, resizable columns, stage auto-reload, bootstrap. Loads LAST.
// Resizer and hide/show logic adapted from Waku (MIT).

const TITLES = {stage: "舞台", settings: "設定"};

function render(){
  const v = (location.hash || "#stage").slice(1);
  const view = TITLES[v] ? v : "stage";
  document.querySelectorAll("nav a").forEach(a => a.classList.toggle("on", a.dataset.v === view));
  document.querySelectorAll(".view").forEach(el => el.classList.toggle("on", el.id === "view-" + view));
  document.getElementById("title").textContent = TITLES[view];
  document.getElementById("reload-stage").style.display = view === "stage" ? "" : "none";
  if (view === "settings") refreshSettings();
  syncSub();
}

function syncSub(){
  if (!STATUS) return;
  const parts = [];
  parts.push(STATUS.logged_in ? "已登入 " + STATUS.email : "尚未登入");
  if (STATUS.space_id && STATUS.app_id) parts.push(`Space ${STATUS.space_id} / App ${STATUS.app_id}`);
  document.getElementById("sub").textContent = parts.join(" · ");
}

// Called after login, logout or a new Space/App choice.
function onLoginChanged(){
  syncSub();
  CHAT.length = 0; syncChatLog();
}

// --- stage: reload the iframe when any file in stage/ changes
function reloadStage(){
  const f = document.getElementById("stage");
  try { f.contentWindow.location.reload(); } catch(e){ f.src = f.src; }
}
function watchStage(){
  const es = new EventSource("/api/stage/events");
  es.addEventListener("change", reloadStage);
  // EventSource reconnects by itself after a server restart ("retry: 2000").
}

// --- resizable columns: drag the thin handle between nav|main and main|dock.
function wireResizer(id, cssVar, key, fromRight, min, max){
  const el = document.getElementById(id);
  el.onmousedown = e => {
    e.preventDefault();
    document.body.classList.add("resizing");
    const move = ev => {
      let w = fromRight ? (window.innerWidth - ev.clientX) : ev.clientX;
      w = Math.max(min, Math.min(max, w));
      document.documentElement.style.setProperty(cssVar, w + "px");
      localStorage.setItem(key, w);
    };
    const up = () => { document.body.classList.remove("resizing");
      document.removeEventListener("mousemove", move); document.removeEventListener("mouseup", up); };
    document.addEventListener("mousemove", move);
    document.addEventListener("mouseup", up);
  };
}
function wireChrome(){
  const nw = localStorage.getItem("navW"); if (nw) document.documentElement.style.setProperty("--nav-w", nw + "px");
  const dw = localStorage.getItem("dockW"); if (dw) document.documentElement.style.setProperty("--dock-w", dw + "px");
  wireResizer("nav-resizer", "--nav-w", "navW", false, 140, 360);
  wireResizer("dock-resizer", "--dock-w", "dockW", true, 260, 720);
  const setNav = v => { document.body.classList.toggle("nav-hidden", v); localStorage.setItem("navHidden", v ? "1" : "0"); };
  document.getElementById("nav-toggle").onclick = () => setNav(true);
  document.getElementById("nav-reopen").onclick = () => setNav(false);
  setNav(localStorage.getItem("navHidden") === "1");
  document.getElementById("reload-stage").onclick = reloadStage;
}

async function boot(){
  wireChrome(); wireDock(); watchStage();
  await loadStatus();
  if (!STATUS){ document.getElementById("sub").textContent = "連不到本機程式"; return; }
  document.body.classList.toggle("mock", !!STATUS.mock);
  syncSettingsBadge();
  // Not configured (or not logged in after a restart): open Settings first.
  if (!isConfigured() && location.hash !== "#settings") location.hash = "#settings";
  else render();
}

window.addEventListener("hashchange", render);
boot();
