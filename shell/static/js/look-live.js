// A new 外觀 (docs/adr/0023) in a window that is open: VCStage, 我的工具 and the 確認視窗 load this file. No window loads again,
// so what the student types, chose or did not save stays.
// Each window asks its own port for the version, because the three ports are three origins. A version is not a message that
// can get lost: after a restart of VCStage or a missed second, the next answer still tells that the window is behind.
// In VCStage this file also cares for the page on the stage.

const LOOK_EVERY_MS = 1000;
const LOOK_WAIT_MS = 10000;
let LOOK_NOW = null;     // the last version from the server; null before the first answer. "": there is no 外觀
let LOOK_SHOWN = null;   // the version that this window shows; null: nobody knows
let LOOK_BUSY = false;
const STAGE_LOOK = new WeakMap();   // the document of a page on the stage: the version that it shows

async function followLook(){
  if (LOOK_BUSY) return;
  LOOK_BUSY = true;
  try {
    const answer = await fetch("/static/look-version.json", {cache: "no-store", signal: AbortSignal.timeout(LOOK_WAIT_MS)});
    if (answer.ok) await putLookOn((await answer.json()).version);
  } catch(e){}   // the local program stopped, or a stylesheet did not come: the old look stays, and the next time tries again
  LOOK_BUSY = false;
}

async function putLookOn(version){
  const page = stagePage();
  // A page that is new here loaded after the answer before this one, so it shows that version or a newer one.
  // At the first answer there was none before: the page then loaded a moment ago, and counts as new.
  if (page && !STAGE_LOOK.has(page)) STAGE_LOOK.set(page, LOOK_NOW ?? version);
  if (page) rememberFiles(page);
  if (LOOK_NOW === null && !version) LOOK_SHOWN = version;   // a project without a 外觀 has nothing to put on
  LOOK_NOW = version;
  if (LOOK_SHOWN !== version){
    if (document.getElementById("own-brand")) await newLookInMenu(version);   // look.js, only in VCStage
    await newLookIn(document, version);
    LOOK_SHOWN = version;
  }
  if (page && STAGE_LOOK.get(page) !== version && page.readyState === "complete") await newLookOnStage(page, version);
}

// The colours, the fonts, the corners and the tab icon. The new address makes the browser read them again.
async function newLookIn(doc, version){
  for (const icon of linksTo(doc, "/static/look-icon")) icon.href = lookAddress("look-icon", version);
  await Promise.all(linksTo(doc, "/static/look.css").map(old => changeSheet(old, version)));
}

const lookAddress = (file, version) => `${location.origin}/static/${file}?${version || "original"}`;

const linksTo = (doc, path) => [...doc.querySelectorAll("link")].filter(link => pathHere(link.href) === path);

// The old stylesheet stays until the new one is there, so there is no moment without colours.
function changeSheet(old, version){
  return new Promise((done, fail) => {
    const next = old.cloneNode();
    const end = isThere => {
      clearTimeout(timer);
      (isThere ? old : next).remove();
      isThere ? done() : fail(new Error("look.css"));
    };
    const timer = setTimeout(() => end(false), LOOK_WAIT_MS);
    next.onload = () => end(true);
    next.onerror = () => end(false);
    next.href = lookAddress("look.css", version);
    old.after(next);   // the same place, so the same rules win
  });
}

// ---------- the page on the stage. A page that only links look.css gets the new one, and what the student typed there stays.
// A page that uses the 外觀 in another way loads again, because only the page itself can read it again.

function stagePage(){
  try { return document.getElementById("stage")?.contentDocument || null; }
  catch(e){ return null; }   // a page of another site
}

async function newLookOnStage(page, version){
  const windows = windowsIn(page.defaultView);
  for (const one of windows) if (await usesLookInAnotherWay(one)){
    // While a page asks an agent, a reload must wait (docs/adr/0008). Then the next time asks again.
    const r = await postJSON("/api/stage/check");
    if (!r.ok || r.data.hold || stagePage() !== page) return;
    STAGE_LOOK.set(page, version);   // one reload is enough, also when the page takes long to leave
    return reloadStage();            // main.js
  }
  for (const one of windows) await newLookIn(one.document, version);
  STAGE_LOOK.set(page, version);
}

// The window of the page and of the frames in it. Not those of another site: they cannot use the 外觀.
function windowsIn(top){
  const found = [top];
  for (let at = 0; at < top.length; at++){
    try { if (top[at].document) found.push(...windowsIn(top[at])); } catch(e){}
  }
  return found;
}

// The browser writes down which files a page loaded, and stops at 250. Each question to the database counts too, so a page
// that is open for long needs more room.
const MOST_ENTRIES = 250, MORE_ENTRIES = 10000;
const HAS_ROOM = new WeakSet();   // the documents that got more room before their list was full

function rememberFiles(page){
  for (const {document: doc, performance} of windowsIn(page.defaultView)){
    if (HAS_ROOM.has(doc) || performance.getEntriesByType("resource").length >= MOST_ENTRIES) continue;
    performance.setResourceTimingBufferSize(MORE_ENTRIES);
    HAS_ROOM.add(doc);
  }
}

const READS_COLOURS = /getComputedStyle|computedStyleMap/;   // a program that reads a colour, for example for a chart

async function usesLookInAnotherWay(win){
  const loaded = win.performance.getEntriesByType("resource").map(entry => entry.name), files = loaded.map(pathHere);
  if (loaded.length >= (HAS_ROOM.has(win.document) ? MORE_ENTRIES : MOST_ENTRIES)) return true;   // nobody knows what else it loaded
  if ([pathHere(win.location.href), ...files].some(path => path.startsWith("/stage/look/")
      || path === "/static/look-icon" || path === "/static/look-name.json")) return true;
  const links = linksTo(win.document, "/static/look.css").length;
  if (!links) return files.includes("/static/look.css");   // an @import, or a program that read it
  if (READS_COLOURS.test(win.document.documentElement.outerHTML)) return true;
  const programs = new Set([...loaded, ...[...win.document.scripts].map(script => script.src)]
    .filter(address => /\.m?js$/.test(pathHere(address))));
  for (const address of programs){
    const answer = await fetch(address, {signal: AbortSignal.timeout(LOOK_WAIT_MS)});
    if (READS_COLOURS.test(await answer.text())) return true;
  }
  return false;
}

// The path of an address of this port, or "". Windows finds LOOK too, so the folder and the end are in small letters.
function pathHere(address){
  try {
    const url = new URL(address), path = decodeURIComponent(url.pathname);
    return url.origin !== location.origin ? "" : path.replace(/^\/stage\/look\//i, "/stage/look/");
  } catch(e){ return ""; }   // no address, or a broken one
}

followLook();
setInterval(followLook, LOOK_EVERY_MS);
document.addEventListener("visibilitychange", followLook);   // the browser slows the clock of a tab that nobody sees
