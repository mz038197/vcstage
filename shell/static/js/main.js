// Page head, resizable columns, stage auto-reload, bootstrap. Loads LAST.
// Resizer and hide/show logic adapted from Waku (MIT).
// The left menu has only the student's pages; the agent settings live in the dock.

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

function currentPage(){
  const file = hashFile();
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
  settings: '<circle cx="12" cy="12" r="3"/><path d="M12 2v3M12 19v3M2 12h3M19 12h3M4.9 4.9l2.1 2.1M17 17l2.1 2.1M4.9 19.1L7 17M17 7l2.1-2.1"/>',
  info:     '<circle cx="12" cy="12" r="9"/><path d="M12 11v6M12 7.5v.5"/>',
};
const icon = name => `<svg class="ico" viewBox="0 0 24 24" aria-hidden="true">${ICONS[name] || ICONS.page}</svg>`;

function renderNav(){
  const cur = currentPage();
  document.getElementById("pages").innerHTML = PAGES.map(p =>
    `<a href="#/${esc(encodeURI(p.file))}" class="${p === cur ? "on" : ""}">${icon(p.icon)}<span>${esc(p.title)}</span></a>`).join("");
}

// Shows the page the hash names. Returns true when the iframe got a new page.
function showPage(){
  const page = currentPage();
  // a page that left pages.json (or a bad hash): point the hash at the page we show
  if (location.hash && hashFile() !== page.file)
    history.replaceState(null, "", location.pathname + location.search + "#/" + encodeURI(page.file));
  renderNav();
  document.title = page.title + " · VCStage";
  const f = document.getElementById("stage"), src = stageUrl(page.file);
  if (f.getAttribute("src") === src) return false;
  f.setAttribute("src", src);
  return true;
}

// Called after login, logout or a new Space/App choice.
function onLoginChanged(){
  CHAT.length = 0; syncChatLog();
  loadSessions(true);   // a new login or a new App: open its newest Session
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
}

async function boot(){
  wireChrome(); wireDock(); watchStage();
  await loadPages(); showPage();
  window.addEventListener("hashchange", showPage);
  await loadStatus();
  if (!STATUS){ syncConn(); return; }   // the chip says "連不到本機程式"
  document.body.classList.toggle("mock", !!STATUS.mock);
  loadSessions(true);   // F5 or a restart: open the newest Session again
  // First run: open the agent settings. After a restart (only the password is gone)
  // loadStatus -> syncConn already shows the re-login card in the dock instead.
  if (connState() === "setup") openSettings();
}

boot();
