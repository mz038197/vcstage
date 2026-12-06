// Page head, resizable columns, stage auto-reload, bootstrap. Loads LAST.
// Resizer and hide/show logic adapted from Waku (MIT).
// The left menu has only the student's pages; the agent settings live in the dock.

// --- pages: the student lists them in stage/pages.json, so they never edit shell/.
// [{"title": "舞台", "file": "index.html"}, {"title": "關於", "file": "about.html"}]
// The URL hash keeps the open page: #/about.html
const DEFAULT_PAGES = [{title: "舞台", file: "index.html"}];
let PAGES = DEFAULT_PAGES;

function safePage(p){
  // a plain relative path inside stage/: no "..", no leading "/", no "http:"
  return p && typeof p.title === "string" && typeof p.file === "string" &&
    /^[\w\-./]+$/.test(p.file) && !p.file.startsWith("/") && !p.file.split("/").includes("..");
}

async function loadPages(){
  try {
    const res = await fetch("/stage/pages.json", {cache: "no-store"});
    const list = res.ok ? (await res.json()).filter(safePage) : [];
    PAGES = list.length ? list : DEFAULT_PAGES;
  } catch(e){ PAGES = DEFAULT_PAGES; }   // missing or broken JSON: keep one page
}

function currentPage(){
  const file = decodeURIComponent(location.hash.replace(/^#\/?/, ""));
  return PAGES.find(p => p.file === file) || PAGES[0];
}

function renderNav(){
  const cur = currentPage();
  document.getElementById("pages").innerHTML = PAGES.map(p =>
    `<a href="#/${esc(p.file)}" class="${p === cur ? "on" : ""}">${esc(p.title)}</a>`).join("");
}

function showPage(){
  const page = currentPage();
  renderNav();
  document.getElementById("title").textContent = page.title;
  const f = document.getElementById("stage"), src = "/stage/" + page.file;
  if (f.getAttribute("src") !== src) f.setAttribute("src", src);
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
  es.addEventListener("change", async () => {   // pages.json may have changed too
    await loadPages(); showPage(); reloadStage();
  });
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
  await loadPages(); showPage();
  window.addEventListener("hashchange", showPage);
  await loadStatus();
  if (!STATUS){ document.getElementById("sub").textContent = "連不到本機程式"; return; }
  document.body.classList.toggle("mock", !!STATUS.mock);
  syncSub();
  // First run: open the agent settings. After a restart (only the password is gone)
  // loadStatus -> syncConn already shows the re-login card in the dock instead.
  if (connState() === "setup") openSettings();
}

boot();
