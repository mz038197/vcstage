// Page head, resizable columns, stage auto-reload, bootstrap. Loads LAST.
// Resizer and hide/show logic adapted from Waku (MIT).
// The left menu has only the student's pages; the agent settings live in the dock.

// --- pages: the student lists them in stage/pages.json, so they never edit shell/.
// [{"title": "舞台", "file": "index.html"}, {"title": "關於", "file": "about.html"}]
// The URL hash keeps the open page: #/about.html
const DEFAULT_PAGES = [{title: "舞台", file: "index.html"}];
let PAGES = DEFAULT_PAGES;

function isSafePage(p){
  // a relative path inside stage/: letters of any language (中文 too), digits, spaces, _ - . /
  // no "..", no leading "/", so no "http:" either
  return p && typeof p.title === "string" && typeof p.file === "string" &&
    /^[\p{L}\p{N}\p{M}_\-. /]+$/u.test(p.file) &&
    !p.file.startsWith("/") && !p.file.split("/").includes("..");
}

async function loadPages(){
  try {
    const res = await fetch("/stage/pages.json", {cache: "no-store"});
    const list = res.ok ? (await res.json()).filter(isSafePage) : [];
    PAGES = list.length ? list : DEFAULT_PAGES;
  } catch(e){ PAGES = DEFAULT_PAGES; }   // missing or broken JSON: keep one page
}

function hashFile(){
  try { return decodeURIComponent(location.hash.replace(/^#\/?/, "")); }
  catch(e){ return ""; }   // a broken hash such as #%E0: show the first page
}

function currentPage(){
  const file = hashFile();
  return PAGES.find(p => p.file === file) || PAGES[0];
}

// "/stage/關於.html" -> "/stage/%E9%97%9C%E6%96%BC.html", one path part at a time
const stageUrl = file => "/stage/" + file.split("/").map(encodeURIComponent).join("/");

function renderNav(){
  const cur = currentPage();
  document.getElementById("pages").innerHTML = PAGES.map(p =>
    `<a href="#/${esc(encodeURI(p.file))}" class="${p === cur ? "on" : ""}">${esc(p.title)}</a>`).join("");
}

// Shows the page the hash names. Returns true when the iframe got a new page.
function showPage(){
  const page = currentPage();
  // a page that left pages.json (or a bad hash): point the hash at the page we show
  if (location.hash && hashFile() !== page.file)
    history.replaceState(null, "", location.pathname + location.search + "#/" + encodeURI(page.file));
  renderNav();
  document.getElementById("title").textContent = page.title;
  document.title = page.title + " · VCStage";
  const f = document.getElementById("stage"), src = stageUrl(page.file);
  if (f.getAttribute("src") === src) return false;
  f.setAttribute("src", src);
  return true;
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
let STAGE_SEEN = 0;   // the last stage version this page has shown

function reloadStage(){
  const f = document.getElementById("stage");
  try { f.contentWindow.location.reload(); } catch(e){ f.src = f.src; }
}
// Show stage version v, once. The watcher event and checkStage() can both report it.
async function applyStageVersion(v){
  if (v <= STAGE_SEEN) return;
  STAGE_SEEN = v;
  await loadPages();                  // pages.json may have changed too
  if (!showPage()) reloadStage();     // a new page loads by itself; reload only the same page
}

// After an agent reply: the agent may have written a file in its last second,
// before the watcher's next poll. Ask the server to look now. No change: no reload.
async function checkStage(){
  const r = await postJSON("/api/stage/check");
  if (r.ok) await applyStageVersion(r.data.version);
}

function watchStage(){
  const es = new EventSource("/api/stage/events");
  es.addEventListener("hello", e => { STAGE_SEEN = Number(e.data); });
  es.addEventListener("change", e => applyStageVersion(Number(e.data)));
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
