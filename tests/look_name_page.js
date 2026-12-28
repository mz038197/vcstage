// The top of the menu and the tab title with the name and the logo of the student, for tests/test_look_name.py:
// node look_name_page.js <shell/static> <the answer of /static/look-name.json, or "none"> <hash>
// It starts look.js and main.js as the browser does. The browser, the server and the other scripts are fakes.
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const [, , STATIC, ANSWER, HASH] = process.argv;
const HTML = fs.readFileSync(path.join(STATIC, "index.html"), "utf-8");

class Element {
  constructor(tag, id){
    Object.assign(this, { tag, id, children: [], attributes: {}, hidden: false, style: {}, classList: { toggle() {} } });
  }
  setAttribute(name, value){ this.attributes[name] = value; }
  getAttribute(name){ return this.attributes[name] ?? null; }
  addEventListener() {}
  replaceChildren(...children){ this.children = children; }
  get contentDocument(){ return null; }
}

const elements = {};
for (const [, tag, id, rest] of HTML.matchAll(/<(\w+)[^>]*? id="([\w-]+)"([^>]*)>/g)){
  elements[id] = new Element(tag, id);
  elements[id].hidden = / hidden\b/.test(rest);
}
const titles = [];   // each title that the tab had
const api = {
  "/static/look-name.json": ANSWER === "none" ? { ok: false, status: 0, data: {} } : { ok: true, status: 200, data: JSON.parse(ANSWER) },
  "/api/my-tools/page": { ok: true, status: 200, data: { url: "http://127.0.0.1:1/" } },
  "/api/look": { ok: true, status: 200, data: { title: "", items: [] } },
};
const nothing = () => {};
const page = vm.createContext({
  console, STATUS: null, LOCAL_URL: "", PLATFORM_EVERY_MS: 1, esc: text => String(text), URLSearchParams,
  getJSON: async url => api[url],
  fetch: async () => ({ ok: true, json: async () => [{ title: "菜單", file: "index.html" }] }),
  location: { hash: HASH, pathname: "/", search: "" }, history: { replaceState: nothing },
  localStorage: { getItem: () => null, setItem: nothing },
  addEventListener: nothing, setInterval: nothing, EventSource: class { addEventListener() {} },
  document: {
    getElementById: id => elements[id] ?? null, createElement: tag => new Element(tag),
    body: new Element("body"), set title(text){ titles.push(text); },
  },
  ...Object.fromEntries(["wireDock", "wireAuth", "wireLights", "noteKeysOfStage", "noteDragOfStage", "loadStatus", "syncConn"]
    .map(name => [name, nothing])),
});
page.window = page;
for (const file of ["look.js", "main.js"]) vm.runInContext(fs.readFileSync(path.join(STATIC, "js", file), "utf-8"), page);

setTimeout(() => {
  const own = elements["own-brand"];
  console.log(JSON.stringify({
    titles, wordmark: !elements.wordmark.hidden, own: !own.hidden,
    parts: own.children.map(one => typeof one === "string" ? one : { tag: one.tag, src: one.src, alt: one.alt }),
  }));
}, 20);
