// Page head, resizable columns, stage auto-reload, bootstrap. Loads LAST.
// The left menu has the student's pages and 我的工具; the connection settings live in the dock.

// --- pages: the student lists them in stage/pages.json, so a new page needs no change in shell/.
// [{"title": "舞台", "file": "index.html", "icon": "home"}, {"title": "關於", "file": "about.html", "icon": "info"}]
// The URL hash keeps the open page: #/about.html
const DEFAULT_PAGES = [{title: "舞台", file: "index.html", icon: "home"}];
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

// --- 我的工具 (docs/adr/0009): a page of VCStage on its own port, in a frame of its own.
// Its hash is #tools. The hash of a student page starts with #/, so a page with the name "tools" still works.
let TOOLS_PAGE = null;   // the last /api/my-tools/page answer: {url} or {message}; null = not on this computer
let STAGE_FILE = "";     // the page on the stage; it stays there while 我的工具 is open

const toolsOpen = () => !!TOOLS_PAGE && location.hash === "#tools";

async function loadToolsPage(){
  const r = await getJSON("/api/my-tools/page");
  if (r.ok) TOOLS_PAGE = r.data;
  else if (r.status !== 0) TOOLS_PAGE = null;   // another computer; with status 0 the local program stopped
}

function showTools(){
  const open = toolsOpen(), problem = TOOLS_PAGE && TOOLS_PAGE.message || "";
  document.getElementById("tools-menu").hidden = !TOOLS_PAGE;
  document.getElementById("tools-link").className = open ? "on" : "";
  document.getElementById("tools-note").textContent = problem;
  document.getElementById("view-stage").classList.toggle("off", open);
  document.getElementById("view-tools").classList.toggle("off", !open);
  const say = document.getElementById("tools-problem"), frame = document.getElementById("tools-frame");
  say.textContent = problem && problem + " 舞台和對話照常能用。";
  say.hidden = !problem;
  frame.hidden = !!problem;
  // The frame loads at the first visit. After a restart of VCStage the page has another address.
  const url = TOOLS_PAGE && TOOLS_PAGE.url;
  if (url && (open || frame.src) && frame.src !== url) frame.src = url;
}

function currentPage(){
  const file = toolsOpen() ? STAGE_FILE : hashFile();
  return PAGES.find(p => p.file === file) || PAGES[0];
}

// "/stage/關於.html" -> "/stage/%E9%97%9C%E6%96%BC.html", one path part at a time
const stageUrl = file => "/stage/" + file.split("/").map(encodeURIComponent).join("/");

// --- menu icons: "icon" in pages.json names one of these. A missing or unknown name gives "page".
// Line icons on a 24 x 24 grid, drawn with the text color.
const ICONS = {
  home:     '<path d="M3 11l9-7 9 7"/><path d="M5 10v10h5v-6h4v6h5V10"/>',
  page:     '<path d="M6 3h8l4 4v14H6z"/><path d="M14 3v4h4"/><path d="M9 12h6M9 16h6"/>',
  list:     '<path d="M9 6h11M9 12h11M9 18h11"/><circle cx="4.5" cy="6" r="1"/><circle cx="4.5" cy="12" r="1"/><circle cx="4.5" cy="18" r="1"/>',
  check:    '<rect x="4" y="4" width="16" height="16" rx="3"/><path d="M8 12l3 3 5-6"/>',
  table:    '<rect x="3" y="5" width="18" height="14" rx="2"/><path d="M3 10h18M9 10v9"/>',
  chart:    '<path d="M4 20V4"/><path d="M4 20h16"/><path d="M8 16v-4M12 16V8M16 16v-6"/>',
  calendar: '<rect x="3" y="5" width="18" height="16" rx="2"/><path d="M3 10h18M8 3v4M16 3v4"/>',
  chat:     '<path d="M4 5h16v11H9l-5 4z"/>',
  user:     '<circle cx="12" cy="8" r="4"/><path d="M4 21c1-4 4-6 8-6s7 2 8 6"/>',
  star:     '<path d="M12 3l2.8 5.8 6.2.9-4.5 4.4 1 6.3L12 17.5 6.5 20.4l1-6.3L3 9.7l6.2-.9z"/>',
  book:     '<path d="M4 4h7a2 2 0 0 1 2 2v14a2 2 0 0 0-2-2H4z"/><path d="M20 4h-5a2 2 0 0 0-2 2v14a2 2 0 0 1 2-2h5z"/>',
  image:    '<rect x="3" y="4" width="18" height="16" rx="2"/><circle cx="9" cy="10" r="2"/><path d="M21 17l-5-5-9 8"/>',
  map:      '<path d="M9 4l-6 2v14l6-2 6 2 6-2V4l-6 2z"/><path d="M9 4v14M15 6v14"/>',
  cart:     '<path d="M3 4h2l2.5 11h11L21 7H6.5"/><circle cx="9" cy="19" r="1.5"/><circle cx="17" cy="19" r="1.5"/>',
  tool:     '<path d="M14.5 6.5a4 4 0 0 1 5-3.4l-2.6 2.6 1.4 1.4 2.6-2.6a4 4 0 0 1-5.3 4.7L7 17.8a2 2 0 0 1-2.8-2.8l8.6-8.6"/>',
  settings: '<circle cx="12" cy="12" r="3"/><path d="M12 2v3M12 19v3M2 12h3M19 12h3M4.9 4.9l2.1 2.1M17 17l2.1 2.1M4.9 19.1L7 17M17 7l2.1-2.1"/>',
  info:     '<circle cx="12" cy="12" r="9"/><path d="M12 11v6M12 7.5v.5"/>',
};
const icon = name => `<svg class="ico" viewBox="0 0 24 24" aria-hidden="true">${ICONS[name] || ICONS.page}</svg>`;

function renderNav(){
  const cur = toolsOpen() ? null : currentPage();
  document.getElementById("pages").innerHTML = PAGES.map(p =>
    `<a href="#/${esc(encodeURI(p.file))}" class="${p === cur ? "on" : ""}">${icon(p.icon)}<span>${esc(p.title)}</span></a>`).join("");
}

// Shows the page the hash names. Returns true when the iframe got a new page.
function showPage(){
  const page = currentPage(), tools = toolsOpen();
  STAGE_FILE = page.file;
  // a page that left pages.json (or a bad hash): point the hash at the page we show
  if (!tools && location.hash && hashFile() !== page.file)
    history.replaceState(null, "", location.pathname + location.search + "#/" + encodeURI(page.file));
  renderNav();
  showTools();
  showTitle();
  const f = document.getElementById("stage"), src = stageUrl(page.file);
  if (f.getAttribute("src") === src) return false;
  f.setAttribute("src", src);
  return true;
}

function showTitle(){
  document.title = (toolsOpen() ? "我的工具" : currentPage().title) + " · " + PROJECT_NAME;
}

// Called after login, logout or a new Space/App choice.
function onLoginChanged(){
  CHAT.length = 0; syncChatLog();
  loadSessions(true);   // a new login or a new App: open its newest Session
  loadPageHint();   // the hint was for the last login
}

// --- stage scrollbars: the same thin scrollbars as the shell (style.css), on every stage page.
// The student's pages do not have to copy this rule. color-scheme gives a dark track in dark mode.
// A page with look.css has the color of the 外觀, and look.css wins with its color-scheme when the 外觀 is always light or
// always dark. A page without it follows that choice too, and so do its own colors for light and dark: the browser gives
// the iframe the color-scheme of VCStage. When VCStage has no such choice, or the page is open in its own tab, it follows the computer.
const STAGE_SCROLLBARS = `:root{color-scheme:light dark}
*{scrollbar-width:thin;scrollbar-color:transparent transparent}
*:hover{scrollbar-color:var(--page-scrollbar,#d9d8d5) transparent}
@media (prefers-color-scheme:dark){*:hover{scrollbar-color:var(--page-scrollbar,#333338) transparent}}`;

function styleStageScrollbars(){
  try {
    const doc = document.getElementById("stage").contentDocument;
    if (!doc || doc.getElementById("vcstage-scrollbars")) return;
    const s = doc.createElement("style");
    s.id = "vcstage-scrollbars"; s.textContent = STAGE_SCROLLBARS;
    (doc.head || doc.documentElement).appendChild(s);   // last, so it wins over the page's own rule
  } catch(e){}   // a page from another origin: leave it as it is
}

// --- stage: reload the iframe when a file in stage/ changes. A change in stage/look/ is for look-live.js
let STAGE_SEEN = null;   // the last stage version this page has shown; null before the first hello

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
  es.addEventListener("hello", e => {
    const v = Number(e.data);
    if (STAGE_SEEN !== null) loadToolsPage().then(showPage);   // VCStage may have started again, with a new port
    if (STAGE_SEEN !== null){ loadPageHint(); readAgentRequest(); }
    if (STAGE_SEEN !== null) projectFilesChanged();   // and nobody knows what changed without a connection
    // a reconnect: the version may have changed while there was no connection
    if (STAGE_SEEN !== null && v > STAGE_SEEN) applyStageVersion(v);
    else STAGE_SEEN = v;   // the first connect, or a restarted server that counts from 0 again
  });
  es.addEventListener("change", e => applyStageVersion(Number(e.data)));
  es.addEventListener("agents-change", () => { projectFilesChanged(); loadPageHint(); readAgentRequest(); });   // the stage does not reload
  // EventSource reconnects by itself after a server restart ("retry: 2000").
}

// --- column widths: a drag on a handle sets a CSS width variable, kept in localStorage.
const COLUMNS = [
  {handle: "nav-resizer",  width: "--nav-w",  saved: "navW",  edge: "left",  minPx: 140, maxPx: 360},
  {handle: "dock-resizer", width: "--dock-w", saved: "dockW", edge: "right", minPx: 260, maxPx: 720},
];

function setColumnWidth(col, px){
  const clamped = Math.round(Math.min(col.maxPx, Math.max(col.minPx, px)));
  document.documentElement.style.setProperty(col.width, `${clamped}px`);
  return clamped;
}

function wireColumn(col){
  const handle = document.getElementById(col.handle);
  handle.addEventListener("pointerdown", down => {
    if (down.button !== 0) return;   // only the main button drags
    down.preventDefault();
    handle.setPointerCapture(down.pointerId);   // the handle keeps the pointer, also over the iframe
    document.body.classList.add("resizing");
    const onMove = ev => {
      const px = col.edge === "left" ? ev.clientX : document.documentElement.clientWidth - ev.clientX;
      localStorage.setItem(col.saved, setColumnWidth(col, px));
    };
    // A drag ends on release, and also when the system takes the pointer away (alt-tab, a touch gesture).
    const ENDS = ["pointerup", "pointercancel", "lostpointercapture"];
    const onEnd = () => {
      handle.removeEventListener("pointermove", onMove);
      ENDS.forEach(name => handle.removeEventListener(name, onEnd));
      document.body.classList.remove("resizing");
    };
    handle.addEventListener("pointermove", onMove);
    ENDS.forEach(name => handle.addEventListener(name, onEnd));
  });
}

function wireChrome(){
  for (const col of COLUMNS){
    const saved = Number(localStorage.getItem(col.saved));
    if (saved) setColumnWidth(col, saved);
    wireColumn(col);
  }
  const setNav = v => { document.body.classList.toggle("nav-hidden", v); localStorage.setItem("navHidden", v ? "1" : "0"); };
  document.getElementById("nav-toggle").onclick = () => setNav(true);
  document.getElementById("nav-reopen").onclick = () => setNav(false);
  setNav(localStorage.getItem("navHidden") === "1");
}

async function boot(){
  wireChrome(); wireDock(); wireAuth(); wireLights(); watchStage();
  document.getElementById("stage").addEventListener("load", styleStageScrollbars);
  document.getElementById("stage").addEventListener("load", noteKeysOfStage);
  document.getElementById("stage").addEventListener("load", noteDragOfStage);
  styleStageScrollbars();   // the first page may be loaded already
  noteKeysOfStage();
  noteDragOfStage();
  document.getElementById("tools-link").innerHTML = icon("tool") + "<span>我的工具</span>";
  await Promise.all([loadPages(), loadToolsPage(), loadLookName()]);
  showPage();
  loadLookProblem();
  window.addEventListener("hashchange", showPage);
  // Check the 連線狀態 again now and then. When the local program stopped, see if it is back.
  // On another computer the answer stays the same: do not ask again.
  setInterval(() => { if (!document.hidden && !LOCAL_URL) STATUS ? syncAgent() : loadStatus(); }, PLATFORM_EVERY_MS);
  await loadStatus();
  if (!STATUS){ syncConn(); return; }   // the chip says "連不到本機程式" or "不能在這台電腦聊天"
  document.body.classList.toggle("mock", !!STATUS.mock);
  reopenAgentWindow();
  loadPageHint();
  loadSessions(true);   // F5 or a restart: open the newest Session again
  // First run: open the connection settings. After a restart (only the password is gone)
  // loadStatus -> syncConn already shows the re-login card in the dock instead.
  if (connState() === "setup") openSettings();
}

boot();
