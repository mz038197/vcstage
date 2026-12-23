// The window of one agent, and the names in the lists that open it, for tests/test_agent_page.py:
// node agent_page.js <shell/static> <test>
// The browser and the server are fakes. The plan of an agent has the same fields as in shell/agent_details.py.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const STATIC = process.argv[2];
const settle = () => new Promise(resolve => setTimeout(resolve, 5));

// ---------- a small page: only what window.js, tools/dom.js and agent.js use
class Element {
  constructor(tag){
    Object.assign(this, { tag, children: [], attributes: {}, disabled: false, own: "" });
    this.classList = { toggle: (name, on) => {
      const names = new Set((this.attributes.class || "").split(" ").filter(Boolean));
      on ? names.add(name) : names.delete(name);
      this.attributes.class = [...names].join(" ");
    } };
  }
  setAttribute(name, value){ this.attributes[name] = String(value); }
  append(...children){ for (const one of children) this.children.push(typeof one === "object" ? one : new Text(one)); }
  replaceChildren(...children){ this.children = []; this.append(...children); }
  remove(){}
  select(){}
  get textContent(){ return this.children.map(one => one.textContent).join(""); }
  set textContent(text){ this.children = [new Text(text)]; }
  get all(){ return this.children.flatMap(one => one instanceof Element ? [one, ...one.all] : []); }
  querySelectorAll(){ return this.all.filter(one => ["button", "summary", "input", "select", "textarea"].includes(one.tag)); }
  contains(one){ return one === this || this.all.includes(one); }
  focus(){ page.document.activeElement = this; }
}
class Text { constructor(text){ this.textContent = String(text); } }

const plans = [];        // the body of each question for a plan
const told = [];         // what the window told VCStage
let answer = {};         // the answer to the next question for a plan: {ok, …}
let running = null;      // the work of another window
let copies = true;       // the browser gives the clipboard
let reloads = 0;
let page;

function open(hash){
  const win = new Element("div"), listeners = {}, kept = {};
  page = {
    console, setTimeout, URLSearchParams, Date, Math, JSON, page: null,
    location: { get hash(){ return hash; }, set hash(to){ hash = `#${to}`; }, reload: () => { reloads += 1; } },
    sessionStorage: { getItem: key => kept[key] ?? null, setItem: (key, value) => { kept[key] = value; }, removeItem: key => { delete kept[key]; } },
    navigator: { clipboard: { writeText: async text => { if (!copies) throw new Error("no"); page.copied = text; } } },
    parent: { postMessage: word => told.push(word) },
    document: {
      activeElement: null, body: new Element("body"), createElement: tag => new Element(tag), execCommand: () => false,
      getElementById: () => win, addEventListener: (name, run) => { listeners[name] = run; },
    },
    fetch: async (url, { body }) => {
      if (url === "/window/plan") plans.push(JSON.parse(body));
      return { ok: true, status: 200, json: async () => url === "/window/plan" ? answer : { running, last: null } };
    },
  };
  vm.createContext(page);
  const html = fs.readFileSync(path.join(STATIC, "agent-window", "index.html"), "utf-8");
  for (const [, file] of html.matchAll(/<script src="\/static\/([^"]+)"/g))   // in the order of the page
    vm.runInContext(fs.readFileSync(path.join(STATIC, file), "utf-8"), page, { filename: file });
  Object.assign(page, { win, press: (key, more = {}) => listeners.keydown({ key, preventDefault() {}, ...more }) });
  listeners.DOMContentLoaded();
  return settle();
}

const AGENT = {
  name: "出題老師", purpose: "出選擇題", agent_id: 88, file: null, agent_state: "ok", unhealthy: null, next: null,
  about: "別的地方做的，只能用。要改請到 Agent Builder。", notes: [], details: null, to_copy: null, rename: null,
  pages: [], unnamed_pages: [], maybe_pages: [], unloaded_files: [], use_text: "請讓我的網頁用「出題老師」。", mine: [],
  type: "llm", members: null,
};
const show = (changes = {}, hash = "#do=agent&agent_id=88") => {
  answer = { ok: true, do: "agent", plan_id: "p", window: "agent", kind: "look", my_tool: null, agent: { ...AGENT, ...changes } };
  return open(hash);
};
const text = (element = page.win) => element.textContent;
const byClass = name => page.win.all.filter(one => (one.attributes.class || "").split(" ").includes(name));
const button = name => page.win.querySelectorAll().find(one => one.tag === "button" && one.textContent === name);
const buttons = () => page.win.querySelectorAll().filter(one => one.tag === "button").map(one => one.textContent);
const lamp = () => byClass("light").map(one => one.attributes.class);
const address = () => Object.fromEntries(new URLSearchParams(page.location.hash.replace("#", "")));
const REPAIR = { label: "平台上找不到", text: "它可能被刪掉了。", buttons: [{ text: "重新建立", ask: { do: "send", file: "snack" } }] };
const MINE = [{ text: "修改個性", ask: { do: "edit", file: "snack" } }, { text: "刪除", ask: { do: "delete", file: "snack" } }];

// ---------- the lists: the names are text in HTML
function lists(){
  const nothing = () => "";
  page = {
    console, setTimeout, sessionStorage: { getItem: () => null }, addEventListener() {},
    document: { addEventListener() {}, getElementById: () => null, activeElement: null }, busy: () => false, pagesOfAgent: nothing,
  };
  page.window = page;
  vm.createContext(page);
  for (const file of ["util.js", "agent-window.js", "project-agents.js", "space-agents.js"])
    vm.runInContext(fs.readFileSync(path.join(STATIC, "js", file), "utf-8"), page, { filename: file });
  vm.runInContext(`var SET = {window: {url: "http://127.0.0.1:9/"}, project: [], space: {agents: []}, projectOpen: {}},
    PARTNER = {agents: [], partner: null}, opened = [];
    STATUS = {logged_in: true}; openAgentWindow = (...given) => { opened.push(given); };`, page);
  return code => vm.runInContext(code, page);
}
const ROW = { file: null, name: "出題老師", purpose: "", agent_id: 88, app_id: 1088, state: "ready", label: "", text: "", notes: [], counted_as: [],
              buttons: [], can_chat: true, used: true, details: null };
const nameOf = html => html.match(/<button type="button" class="who" id="([^"]*)" onclick="([^"]*)">([^<]*)<\/button>/);

const tests = {
  // ---------- the light and its words
  async each_state_has_its_light_and_its_words(){
    for (const [state, look, say] of [["ok", "light good lit", "正常"], ["failed", "light red", "失敗"], ["not_ready", "light gray", "還沒好"]]){
      await show({ agent_state: state });
      assert.deepEqual(lamp(), [look]);
      assert.equal(byClass("light")[0].attributes["aria-hidden"], "true");   // the words next to it say it
      assert.ok(text(byClass("state")[0]).startsWith(say));
    }
  },

  async without_an_answer_there_is_no_light_and_the_text_says_so(){
    await show({ agent_state: null, type: null, about: null, details: { step: "檢查 agent", status: 500 } });
    assert.deepEqual(lamp(), []);
    assert.match(text(), /VCStage 現在讀不到它/);
    assert.match(text(), /詳細內容.*500/);
    await show();
    assert.doesNotMatch(text(), /讀不到/);
  },

  async try_again_asks_one_more_time(){
    await show({ agent_state: null, type: null });
    const before = plans.length;
    answer = { ...answer, agent: AGENT };
    button("再試一次").onclick();
    await settle();
    assert.equal(plans.length, before + 1);
    assert.deepEqual(lamp(), ["light good lit"]);
    assert.equal(button("再試一次"), undefined);
  },

  async a_failed_health_check_says_why(){
    await show({ agent_state: "failed", unhealthy: "Agent Builder 檢查過，它現在不能聊天。" });
    assert.deepEqual(lamp(), ["light red"]);
    assert.match(text(byClass("bad")[0]), /它現在不能聊天/);
  },

  // ---------- the left side
  async the_left_side_has_the_name_the_purpose_and_the_pages(){
    await show({ pages: [{ file: "quiz.html", title: "測驗" }, { file: "b.html", title: "第二頁" }], unnamed_pages: [{ file: "c.html", title: "首頁" }],
                 maybe_pages: [{ file: "d.html", title: "遊戲" }], unloaded_files: ["old.js"], notes: ["可以聊天。"] });
    const left = text(byClass("left")[0]);
    for (const part of ["出題老師", "出選擇題", "編號 88", "用在哪幾頁", "測驗、第二頁", "首頁", "遊戲", "old.js", "可以聊天。", "只能用"])
      assert.ok(left.includes(part), part);
    assert.ok(!left.includes("還沒有網頁用到"));
    await show();
    assert.match(text(), /用在哪幾頁還沒有網頁用到/);
  },

  async a_problem_has_its_reason_and_its_button(){
    await show({ agent_state: "failed", next: REPAIR, type: null, use_text: null, about: null });
    assert.match(text(byClass("bad")[0]), /平台上找不到.*它可能被刪掉了。重新建立/);
    button("重新建立").onclick();
    assert.deepEqual([address(), reloads], [{ do: "send", file: "snack" }, 1]);   // the window that this button has today
  },

  async the_buttons_of_a_name_that_nobody_has(){
    const ask = { do: "connect", name: "海盜 & 船長", want: "choose" };
    await show({ agent_state: "not_ready", type: null, use_text: null, about: null, agent_id: null, next: { label: "還沒接上", text: "網頁寫了這個名字。",
      buttons: [{ text: "建立 agent", ask: { do: "create", name: "海盜 & 船長" } }, { text: "從 Space 選一個", ask }] } }, "#do=agent&name=x&mock=1");
    assert.equal(byClass("bad").length, 0);
    button("從 Space 選一個").onclick();
    assert.deepEqual(address(), { ...ask, mock: "1" });
  },

  async an_agent_of_this_project_can_change_and_go_away(){
    await show({ mine: MINE });
    assert.deepEqual(buttons(), ["讓網頁用它", "修改個性", "刪除", "關閉"]);
    button("修改個性").onclick();
    assert.deepEqual(address(), { do: "edit", file: "snack" });
    await show();
    assert.deepEqual(buttons(), ["讓網頁用它", "關閉"]);
  },

  async use_it_is_under_the_pages_also_when_a_page_uses_it(){
    await show({ pages: [{ file: "quiz.html", title: "測驗" }] });
    assert.match(text(), /用在哪幾頁測驗讓網頁用它/);
    await button("讓網頁用它").onclick();
    assert.equal(page.copied, AGENT.use_text);
    assert.match(text(), /複製好了，請貼給 Coding Agent：請讓我的網頁用「出題老師」。/);
    copies = false;
    await show();
    await button("讓網頁用它").onclick();
    assert.match(text(), /請複製這句話，貼給 Coding Agent：請讓我的網頁/);
  },

  async the_words_for_the_coding_agent_can_be_copied(){
    await show({ to_copy: "請修好它。", next: { ...REPAIR, buttons: [] }, rename: { text: "有 1 頁還寫舊名字。", say: "請改名。" } });
    assert.match(text(), /有 1 頁還寫舊名字。/);
    await button("複製給 Coding Agent").onclick();
    assert.equal(page.copied, "請修好它。");
    await button("複製給 Coding Agent 的話").onclick();
    assert.equal(page.copied, "請改名。");
  },

  async other_people_wrote_the_words_so_they_are_only_text(){
    const bad = "<img src=x onerror=alert(1)>";
    await show({ name: bad, purpose: bad });
    assert.ok(text(byClass("left")[0]).includes(bad));
    assert.ok(!page.win.all.some(one => one.tag === "img"));
  },

  // ---------- the right side
  async only_an_agent_of_the_space_has_a_right_side(){
    await show();
    assert.equal(byClass("right").length, 1);
    assert.equal(byClass("right")[0].all.filter(one => one.tag === "h2").length, 0);   // no empty title for the tools and the model
    await show({ type: null, use_text: null });
    assert.deepEqual([byClass("right").length, byClass("left").length], [0, 1]);
  },

  async a_group_names_its_agents_and_each_name_opens(){
    await show({ type: "sequential", members: [{ agent_id: 88, name: "導遊" }, { agent_id: 85, name: "美食家" }] });
    assert.match(text(byClass("right")[0]), /裡面的 agent.*導遊美食家/);
    button("美食家").onclick();
    assert.deepEqual([address(), reloads], [{ do: "agent", agent_id: "85", name: "美食家" }, 1]);
  },

  // ---------- the address, the keyboard and the end
  async the_address_says_which_agent(){
    await show({}, "#do=agent&app_id=1088&name=%E5%B0%8F");
    assert.deepEqual(plans, [{ do: "agent", file: null, app_id: 1088, name: "小", without_old: false }]);
  },

  async esc_and_the_button_close_it(){
    await show();
    page.press("Escape");
    await settle();
    assert.equal(told.at(-1), "agent-window:close");
    await show();
    told.length = 0;
    button("關閉").onclick();
    await settle();
    assert.ok(told.includes("agent-window:close"));
  },

  async tab_stays_in_the_window(){
    await show({ mine: MINE });
    assert.equal(page.document.activeElement, page.win);
    page.press("Tab");
    assert.equal(page.document.activeElement, button("讓網頁用它"));
    page.press("Tab", { shiftKey: true });
    assert.equal(page.document.activeElement, button("關閉"));
  },

  async an_agent_that_is_gone_has_a_title_and_a_way_out(){
    answer = { ok: false, code: "no_such_agent", message: "找不到這個 agent。", details: null, retry: false, file: null };
    await open("#do=agent&agent_id=999");
    assert.match(text(), /現在打不開這個 agent.*找不到這個 agent。/);
    assert.deepEqual(buttons(), ["關閉"]);
  },

  async the_work_of_another_window_does_not_hide_the_agent(){
    running = { do: "create", file: null, name: "別的" };
    await show();
    assert.ok(text().includes("出選擇題"));
    assert.equal(button("關閉").disabled, false);
  },

  // ---------- the lists
  async the_name_of_each_row_opens_its_window(){
    const run = lists();
    for (const [row, id, opens] of [
      [{ ...ROW, file: "snack" }, "who-file:snack", ["agent", "snack", {}]],
      [ROW, "who-name:出題老師", ["agent", null, { name: "出題老師" }]],
      [{ ...ROW, state: "not_connected", agent_id: null, app_id: null, can_chat: false }, "who-name:出題老師", ["agent", null, { name: "出題老師" }]],
    ]){
      page.row = row;
      const [, found, click, name] = nameOf(run("SET.project = [row]; projectRow(row, 0, true, {})"));
      assert.deepEqual([found, name], [id, "出題老師"]);
      run(`opened.length = 0; ${click}`);
      assert.deepEqual(JSON.parse(run("JSON.stringify(opened)")), [opens]);
    }
  },

  async the_name_of_an_agent_of_the_space_opens_its_window(){
    const run = lists();
    for (const [agent_id, opens] of [[88, { agent_id: 88, name: "quiz_teacher" }], [null, { app_id: 1088, name: "quiz_teacher" }]]){
      page.row = { agent_id, app_id: 1088, name: "quiz_teacher", purpose: "", notes: [], can_chat: true, use_text: "x" };
      const [, id, click] = nameOf(run("SET.space.agents = [row]; spaceRow(row, 0)"));
      assert.equal(id, `who-space:${agent_id}/1088`);
      run(`opened.length = 0; ${click}`);
      assert.deepEqual(JSON.parse(run("JSON.stringify(opened)")), [["agent", null, opens]]);
    }
  },

  async after_the_window_closes_the_name_has_the_focus(){
    const run = lists();
    const name = { id: "who-file:snack", focus(){ page.document.activeElement = this; } };
    page.document.getElementById = id => id === name.id ? name : null;
    page.document.body = { children: [] };
    page.frame = { remove() {} };
    page.sessionStorage.removeItem = () => {};
    run(`WINDOW_OPENER = "who-file:snack"; AGENT_WINDOW = frame; var goToRow = () => {}; LOCAL_URL = "x"; closeAgentWindow();`);
    assert.equal(page.document.activeElement, name);
  },
};

let done = false;
process.on("exit", code => { if (!done && code === 0) process.exitCode = 1; });   // a promise that never settles
tests[process.argv[3]]().then(() => { done = true; }, e => { console.error(e); process.exit(1); });
