// A new 外觀 in a window that is open, for tests/test_look_reload.py: node look_reload_page.js <shell/static> <name of a test>
// It runs the scripts of the window as the browser does. The browser and the server are small fakes: SERVER is what the server
// gives now, and next() is the next second.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const [, , STATIC, NAME] = process.argv;
const HERE = "http://127.0.0.1:8790";
const LOOK_LINKS = `<link rel="icon" href="/static/look-icon"><link rel="stylesheet" href="/static/look.css">`;
const SERVER = {
  version: "", name: "", logo: false, problem: { title: "", items: [] }, runs: true, sheet: true, hold: false,
  programs: {},   // the text of a script of a page on the stage
  asked: [],
};

class Element {
  constructor(tag, more = {}){
    Object.assign(this, { tag, children: [], attributes: {}, hidden: false, style: {}, classList: { toggle() {} }, value: "", ...more });
  }
  setAttribute(name, value){ this.attributes[name] = value; if (name === "src") this.onSrc?.(value); }
  getAttribute(name){ return this.attributes[name] ?? null; }
  addEventListener(){}
  append(...children){ this.children.push(...children); }
  replaceChildren(...children){ this.children = children; }
  async decode(){ this.waited = true; }
  get textContent(){ return this.text ?? ""; }
  set textContent(text){ this.text = text; }
}

class Link {
  constructor(doc, rel, address){ Object.assign(this, { doc, rel, address, loaded: true }); }
  get href(){ return new URL(this.address, HERE).href; }
  set href(address){ this.address = address; }
  cloneNode(){ return Object.assign(new Link(this.doc, this.rel, this.address), { loaded: false }); }
  after(next){
    this.doc.links.splice(this.doc.links.indexOf(this) + 1, 0, next);
    setImmediate(() => {
      next.loaded = SERVER.runs && SERVER.sheet;
      next.loaded ? next.onload() : next.onerror();
    });
  }
  remove(){
    this.doc.links = this.doc.links.filter(link => link !== this);
    assert(this.doc.links.some(link => link.loaded && link.href.includes("/static/look.css")), "a moment without colours");
  }
}

class Doc {
  constructor(html, address = HERE + "/", files = []){
    this.html = html;
    this.links = [...html.matchAll(/<link rel="([^"]+)" href="([^"]+)"/g)].map(([, rel, href]) => new Link(this, rel, href));
    this.scripts = [...html.matchAll(/<script[^>]*? src="([^"]+)"/g)].map(([, src]) => ({ src: new URL(src, address).href }));
    this.elements = {};
    for (const [, tag, id, rest] of html.matchAll(/<(\w+)[^>]*? id="([\w-]+)"([^>]*)>/g))
      this.elements[id] = new Element(tag, { id, hidden: / hidden\b/.test(rest) });
    this.body = new Element("body");
    this.documentElement = { outerHTML: html, style: { setProperty(){} } };
    this.readyState = "complete";
    this.titles = [];
    // a browser does not load the icon of a page in a frame
    this.entries = [...this.links.filter(link => link.rel !== "icon").map(link => link.href), ...this.scripts.map(one => one.src), ...files.map(file => new URL(file, address).href)];
    this.room = 250;
    this.defaultView = Object.assign([], {
      document: this, location: { href: address },
      performance: {
        getEntriesByType: () => this.entries.slice(0, this.room).map(name => ({ name })),
        setResourceTimingBufferSize: size => { this.room = size; },
      },
    });
  }
  set title(text){ this.titles.push(text); }
  querySelectorAll(what){ assert.equal(what, "link"); return this.links; }
  getElementById(id){ return this.elements[id] ?? null; }
  createElement(tag){ return new Element(tag); }
  addEventListener(){}
  sheets(){ return this.links.filter(link => link.href.includes("/static/look.css")).map(link => link.address); }
}

// ---------- the server

const json = (data, status = 200) => ({ ok: status === 200, status, json: async () => data, text: async () => JSON.stringify(data) });

async function fakeFetch(address){
  const at = new URL(address, HERE).pathname;
  SERVER.asked.push(at);
  if (!SERVER.runs) throw new TypeError("fetch failed");
  const answers = {
    "/static/look-version.json": { version: SERVER.version },
    "/static/look-name.json": { name: SERVER.name, logo: SERVER.logo },
    "/api/look": SERVER.problem,
    "/api/stage/check": { version: 0, hold: SERVER.hold },
    "/stage/pages.json": [{ title: "菜單", file: "index.html" }],
    "/api/my-tools/page": { url: "http://127.0.0.1:1/" },
  };
  if (at in SERVER.programs) return { ok: true, text: async () => SERVER.programs[at] };
  return at in answers ? json(answers[at]) : json({}, 404);
}

// ---------- the windows

let clock = null;   // what the window does each second
const settle = () => new Promise(done => setTimeout(done, 20));
const next = async () => { await clock(); await settle(); };

const htmlOf = file => fs.readFileSync(path.join(STATIC, file), "utf-8");

function run(doc, files){
  const nothing = () => {};
  const page = vm.createContext({
    console, URL, URLSearchParams, AbortSignal, setTimeout, clearTimeout, fetch: fakeFetch, document: doc,
    setInterval: call => { if (call.name === "followLook") clock = call; },
    location: { origin: HERE, hash: "", pathname: "/", search: "", reload(){ throw new Error("the window loads again"); } },
    history: { replaceState: nothing }, localStorage: { getItem: () => null, setItem: nothing }, addEventListener: nothing,
    EventSource: class { addEventListener(name, call){ (doc.events ??= {})[name] = call; } },
  });
  page.window = page;
  for (const name of ["wireDock", "wireAuth", "wireLights", "noteKeysOfStage", "noteDragOfStage", "syncConn", "isConfigured"]) page[name] = nothing;
  for (const file of files) vm.runInContext(htmlOf(file), page, { filename: file });
}

// VCStage with a page on the stage. files: what the page loaded. stage.page is its document of now.
async function openVCStage(html = LOOK_LINKS, files = [], address = HERE + "/stage/index.html"){
  const doc = new Doc(htmlOf("index.html")), stage = { reloads: 0 };
  stage.load = () => {
    stage.page = new Doc(html, address, files);
    stage.page.defaultView.location.reload = () => { stage.reloads++; stage.load(); };
  };
  stage.load();
  doc.elements.stage.attributes.src = "/stage/index.html";
  Object.defineProperty(doc.elements.stage, "contentDocument", { get: () => stage.page });
  Object.defineProperty(doc.elements.stage, "contentWindow", { get: () => stage.page.defaultView });
  run(doc, ["js/util.js", "js/look.js", "js/main.js", "js/look-live.js"]);
  await settle();
  return { doc, stage };
}

const icons = doc => doc.links.filter(link => link.rel === "icon").map(link => link.address);
const at = (file, version) => `${HERE}/static/${file}?${version}`;

const tests = {
  async a_project_without_a_look_stays_as_it_is(){
    const { doc, stage } = await openVCStage();
    await next();
    assert.deepEqual([doc.sheets(), icons(doc), stage.page.sheets(), stage.reloads],
      [["/static/look.css"], ["/static/look-icon"], ["/static/look.css"], 0]);
    assert.equal(SERVER.asked.filter(one => one === "/static/look-name.json").length, 1);   // only at the start
  },

  async vcstage_puts_everything_on_and_keeps_what_the_student_types(){
    const { doc, stage } = await openVCStage();
    const field = doc.elements.dmsg, messages = doc.elements.messages, tray = doc.elements["image-tray"], page = stage.page;
    field.value = "我想問"; messages.append("正在回答"); tray.append("圖片");
    Object.assign(SERVER, { version: "a1", name: "小明點心店", logo: true });
    await next();
    assert.deepEqual([doc.sheets(), icons(doc)], [[at("look.css", "a1")], [at("look-icon", "a1")]]);
    const [logo, name] = doc.elements["own-brand"].children;
    assert.deepEqual([logo.src, logo.waited, name], ["/static/look-icon?a1", true, "小明點心店"]);
    assert.deepEqual([doc.elements["own-brand"].hidden, doc.elements.wordmark.hidden], [false, true]);
    assert.equal(doc.titles.at(-1), "菜單 · 小明點心店");
    assert.deepEqual([page.sheets(), stage.page === page, stage.reloads], [[at("look.css", "a1")], true, 0]);
    assert.deepEqual([doc.elements.dmsg === field, field.value, messages.children, tray.children], [true, "我想問", ["正在回答"], ["圖片"]]);

    Object.assign(SERVER, { version: "", name: "", logo: false });   // 外觀換回原本的
    await next();
    assert.deepEqual([doc.titles.at(-1), doc.elements.wordmark.hidden, doc.elements["own-brand"].hidden], ["菜單 · VCStage", false, true]);
    assert.deepEqual([doc.sheets(), page.sheets()], [[at("look.css", "original")], [at("look.css", "original")]]);
  },

  async nothing_is_read_again_without_a_change(){
    SERVER.version = "a1";
    const { doc } = await openVCStage();
    await next();
    const before = SERVER.asked.length, sheet = doc.links.at(-1);
    await next();
    await next();
    assert.deepEqual(SERVER.asked.slice(before), ["/static/look-version.json", "/static/look-version.json"]);
    assert.equal(doc.links.at(-1), sheet);
  },

  async a_window_that_opened_with_an_older_look_catches_up(){
    SERVER.version = "a1";   // it changed after the window read its stylesheet and before the first answer
    const { doc } = await openVCStage();
    assert.deepEqual(doc.sheets(), [at("look.css", "a1")]);
  },

  async a_broken_file_says_what_is_wrong_until_the_repair(){
    const { doc } = await openVCStage(), box = doc.elements["look-problem"];
    Object.assign(SERVER, { version: "bad", problem: { title: "外觀的設定有地方不對", items: ["深淺不對"] } });
    await next();
    assert.equal(box.hidden, false);
    assert.equal(box.children[0], "外觀的設定有地方不對");
    assert.deepEqual(box.children[1].children.map(item => item.textContent), ["深淺不對"]);
    Object.assign(SERVER, { version: "good", problem: { title: "", items: [] } });
    await next();
    assert.equal(box.hidden, true);
    assert.deepEqual(doc.sheets(), [at("look.css", "good")]);
  },

  async the_old_look_stays_while_the_new_one_does_not_come(){
    const { doc, stage } = await openVCStage();
    Object.assign(SERVER, { version: "a1", sheet: false });
    await next();
    assert.deepEqual([doc.sheets(), stage.page.sheets()], [["/static/look.css"], ["/static/look.css"]]);
    SERVER.runs = false;   // VCStage stopped
    await next();
    Object.assign(SERVER, { runs: true, sheet: true });
    await next();
    assert.deepEqual([doc.sheets(), stage.page.sheets()], [[at("look.css", "a1")], [at("look.css", "a1")]]);
  },

  async my_tools_and_the_agent_window_keep_what_is_not_saved(){
    for (const file of ["tools/index.html", "agent-window/index.html"]){
      Object.assign(SERVER, { version: "", asked: [] });
      const doc = new Doc(htmlOf(file)), draft = { value: "def add():" };
      assert(doc.scripts.some(script => script.src.endsWith("/static/js/look-live.js")), file);
      (doc.elements.tool ?? doc.elements.win).append(draft);
      run(doc, ["js/look-live.js"]);
      await settle();
      SERVER.version = "a1";
      await next();
      assert.deepEqual([doc.sheets(), icons(doc)], [[at("look.css", "a1")], [at("look-icon", "a1")]]);
      assert.equal((doc.elements.tool ?? doc.elements.win).children[0], draft);
      assert.deepEqual([...new Set(SERVER.asked)], ["/static/look-version.json"]);   // its own port has no more than this
    }
  },

  async a_page_that_uses_the_look_in_another_way_loads_again(){
    const pages = [
      [LOOK_LINKS + `<img src="look/hero.png">`, ["look/hero.png"]],
      [LOOK_LINKS + `<img src="/static/look-icon">`, ["/static/look-icon"]],
      ["<p>沒有連到 look.css</p>", ["LOOK/look.json"]],
      ["<style>@import '/static/look.css'</style>", ["/static/look.css"]],
      [LOOK_LINKS + "<script>getComputedStyle(document.body).color</script>", []],
      [LOOK_LINKS + `<script src="chart.js"></script>`, []],
      [LOOK_LINKS, Array.from({ length: 250 }, (_, number) => `${number}.png`)],   // the list of the browser is full
      ["<p>一頁</p>", [], HERE + "/stage/look/sample.html"],
    ];
    SERVER.programs["/stage/chart.js"] = "const blue = getComputedStyle(box).getPropertyValue('--accent')";
    for (const [html, files, address] of pages){
      SERVER.version = "a1";
      const { stage } = await openVCStage(html, files, address);
      assert.equal(stage.reloads, 0, html);
      SERVER.version = "a2";
      await next();
      await next();
      assert.equal(stage.reloads, 1, html);
    }
  },

  async a_page_that_only_links_the_look_or_does_not_use_it_does_not_load_again(){
    SERVER.programs["/stage/page.js"] = "db.watch(show)";
    for (const [html, files] of [[LOOK_LINKS + `<script src="page.js"></script>`, ["photo.png", "/static/look-font-1.woff2?1"]],
                                 ["<p>舊的網頁</p><script>getComputedStyle(document.body)</script>", ["looks/one.png"]]]){
      SERVER.version = "a1";
      const { stage } = await openVCStage(html, files), page = stage.page;
      await next();
      for (let number = 0; number < 400; number++) page.entries.push(HERE + "/api/db/sql");   // it is open for long
      SERVER.version = "a2";
      await next();
      assert.deepEqual([stage.reloads, page.sheets()], [0, html.includes("look.css") ? [at("look.css", "a2")] : []]);
    }
  },

  async a_page_that_is_open_for_long_and_then_shows_a_file_of_the_look_loads_again(){
    const { stage } = await openVCStage();
    for (let number = 0; number < 400; number++) stage.page.entries.push(HERE + "/api/db/sql");
    stage.page.entries.push(HERE + "/stage/look/hero.png");
    SERVER.version = "a1";
    await next();
    assert.equal(stage.reloads, 1);
  },

  async a_frame_in_the_page_gets_the_look_too(){
    const { stage } = await openVCStage(), inner = new Doc(LOOK_LINKS, HERE + "/stage/inner.html");
    const other = { get document(){ throw new Error("another site"); } };
    stage.page.defaultView.push(inner.defaultView, other);
    SERVER.version = "a1";
    await next();
    assert.deepEqual([stage.page.sheets(), inner.sheets(), stage.reloads], [[at("look.css", "a1")], [at("look.css", "a1")], 0]);
  },

  async a_reload_waits_for_the_answer_to_a_page_question(){
    const { doc, stage } = await openVCStage(LOOK_LINKS + "<script>getComputedStyle(document.body)</script>");
    Object.assign(SERVER, { version: "a1", hold: true });
    await next();
    await next();
    assert.deepEqual([doc.sheets(), stage.reloads], [[at("look.css", "a1")], 0]);
    SERVER.hold = false;
    await next();
    await next();
    assert.equal(stage.reloads, 1);
  },

  async a_page_that_still_loads_gets_the_look_when_it_is_ready(){
    const { stage } = await openVCStage();
    stage.load();   // the student opens another page
    stage.page.readyState = "loading";
    SERVER.version = "a1";
    await next();
    assert.deepEqual(stage.page.sheets(), ["/static/look.css"]);
    stage.page.readyState = "complete";
    await next();
    assert.deepEqual([stage.page.sheets(), stage.reloads], [[at("look.css", "a1")], 0]);
  },

  async a_change_of_a_page_still_loads_the_stage_again(){
    const { doc, stage } = await openVCStage();
    doc.events.hello({ data: "0" });
    SERVER.version = "a1";
    doc.events.change({ data: "1" });
    await settle();
    assert.equal(stage.reloads, 1);
    await next();
    assert.deepEqual([doc.sheets(), stage.page.sheets()], [[at("look.css", "a1")], [at("look.css", "a1")]]);
  },
};

tests[NAME]().then(() => process.exit(0), error => { console.error(error); process.exit(1); });
