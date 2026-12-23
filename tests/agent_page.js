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
  querySelectorAll(){ return this.all.filter(one => ["button", "summary", "input", "select", "textarea"].includes(one.tag)); }   // for each selector
  contains(one){ return one === this || this.all.includes(one); }
  focus(){ page.document.activeElement = this; }
}
class Text { constructor(text){ this.textContent = String(text); } }

const plans = [];        // the body of each question for a plan
const told = [];         // what the window told VCStage
let answer = {};         // the answer to the next question for a plan: {ok, …}
let running = null;      // the work of another window
const saves = [];        // the body of each 儲存
let result = {};         // the answer to the next 儲存. null: it does not arrive
let found = null;        // what VCStage says about the last 儲存, when the window looks for it
let onSave = null;       // runs when a 儲存 arrives. It can give a promise, and then the save waits for it
let copies = true;       // the browser gives the clipboard
let reloads = 0;
let page;

// kept: the sessionStorage. The one of the page before it makes this an F5.
function open(hash, kept = {}){
  const win = new Element("div"), listeners = {};
  page = {
    console, setTimeout, URLSearchParams, Date, Math, JSON, page: null,
    location: { get hash(){ return hash; }, set hash(to){ hash = `#${to}`; }, reload: () => { reloads += 1; } },
    sessionStorage: { getItem: key => kept[key] ?? null, setItem: (key, value) => { kept[key] = value; }, removeItem: key => { delete kept[key]; } },
    navigator: { clipboard: { writeText: async text => { if (!copies) throw new Error("no"); page.copied = text; } } },
    parent: { postMessage: word => told.push(word) },
    document: {
      activeElement: null, body: new Element("body"), createElement: tag => new Element(tag), execCommand: () => false,
      getElementById: id => id === "win" ? win : win.all.find(one => one.attributes.id === id), addEventListener: (name, run) => { listeners[name] = run; },
    },
    fetch: async (url, { body }) => {
      if (url === "/window/plan") plans.push(JSON.parse(body));
      if (url === "/window/answer"){
        saves.push(JSON.parse(body));
        const now = result;
        if (onSave) await onSave();
        if (now === null) throw new Error("no answer");
        return { ok: true, status: 200, json: async () => now };
      }
      return { ok: true, status: 200, json: async () => url === "/window/plan" ? answer : { running, last: null, request: found } };
    },
  };
  vm.createContext(page);
  const html = fs.readFileSync(path.join(STATIC, "agent-window", "index.html"), "utf-8");
  for (const [, file] of html.matchAll(/<script src="\/static\/([^"]+)"/g))   // in the order of the page
    vm.runInContext(fs.readFileSync(path.join(STATIC, file), "utf-8"), page, { filename: file });
  Object.assign(page, { win, storage: kept, press: (key, more = {}) => listeners.keydown({ key, preventDefault() {}, ...more }) });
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
// ---------- the tools
const GROUPS = [
  { mcp_id: 3, name: "vans-mcp", ticked: ["web_search", "old_tool"], note: null, careful: true, details: null,
    tools: [{ name: "list_my_tools", about: "" }, { name: "web_search", about: "上網找資料" }, { name: "send_email", about: "寄信" }] },
  { mcp_id: 8, name: "社團公告板", ticked: [], note: null, careful: false, details: null, tools: [{ name: "club_posts", about: "" }] },
];
const withTools = (changes = {}, tools = {}) => ({ tools: { groups: GROUPS, note: null, details: null, ...tools }, ...changes });
const ticked = (id, names) => GROUPS.map(one => one.mcp_id === id ? { ...one, ticked: names } : one);
const planOf = (groups, plan_id = "p2") => ({ ...answer, plan_id, agent: { ...AGENT, ...withTools({}, { groups }) } });
const boxOf = name => page.win.all.find(one => one.tag === "label" && one.all[1].children[0].textContent === name).all[0];
const boxes = () => page.win.all.filter(one => one.tag === "label").map(one => [one.all[1].children[0].textContent, one.all[0].checked]);
const tick = (name, on = true) => { boxOf(name).checked = on; boxOf(name).onchange(); };
const hint = () => page.win.all.find(one => one.attributes.id === "hint").textContent;
const press = async name => { button(name).onclick(); await settle(); await settle(); };
const DONE = { ok: true, name: "出題老師", notes: [], kind: "look" };

const text = (element = page.win) => element.textContent;
const byClass = name => page.win.all.filter(one => (one.attributes.class || "").split(" ").includes(name));
const button = name => page.win.querySelectorAll().find(one => one.tag === "button" && one.textContent === name);
const buttons = () => page.win.querySelectorAll().filter(one => one.tag === "button").map(one => one.textContent);
const lamp = () => byClass("light").map(one => one.attributes.class);
const address = () => Object.fromEntries(new URLSearchParams(page.location.hash.replace("#", "")));
const REPAIR = { label: "平台上找不到", text: "它可能被刪掉了。", buttons: [{ text: "重新建立", ask: { do: "send", file: "snack" } }] };
const MINE = [{ text: "修改個性", ask: { do: "edit", file: "snack" } }, { text: "刪除", ask: { do: "delete", file: "snack" } }];

// ---------- the lists: the names are text in HTML
const heard = {};   // what VCStage does with a message of the window
function lists(){
  const nothing = () => "";
  page = {
    console, setTimeout, sessionStorage: { getItem: () => null }, addEventListener(name, run){ heard[name] = run; },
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

  // ---------- the tools, and 儲存
  async the_tools_are_in_groups_and_the_ticked_ones_come_first(){
    await show(withTools());
    assert.deepEqual(boxes(), [["old_tool", true], ["web_search", true], ["list_my_tools", false], ["send_email", false], ["club_posts", false]]);
    const [vans, club] = byClass("group").map(text);
    assert.match(vans, /^vans-mcp勾了 2 個日曆、寄信和 Discord 的工具，不會先問你。old_tool現在讀不到web_search上網找資料/);
    assert.match(club, /^社團公告板沒有勾club_posts/);
    assert.doesNotMatch(text(), /同組|組員|請告訴老師|App/);
  },

  async a_group_says_what_is_wrong_with_it(){
    await show(withTools({}, { groups: [{ ...GROUPS[0], tools: [], note: "請先做第 3 步授權。" }, GROUPS[1]] }));
    assert.match(text(byClass("group")[0]), /請先做第 3 步授權。web_search現在讀不到old_tool現在讀不到/);
    assert.deepEqual(boxes().map(([name]) => name), ["web_search", "old_tool", "club_posts"]);
    await show(withTools({}, { groups: null, note: "VCStage 看不懂它的工具設定。" }));
    assert.match(text(byClass("right")[0]), /工具VCStage 看不懂它的工具設定。/);
    assert.equal(button("儲存"), undefined);
  },

  async only_a_change_can_be_saved(){
    await show(withTools());
    assert.deepEqual([button("儲存").disabled, hint()], [true, "沒有修改"]);
    tick("send_email");
    assert.deepEqual([button("儲存").disabled, hint()], [false, "有修改，還沒儲存"]);
    assert.match(text(byClass("group")[0]), /勾了 3 個/);
    tick("send_email", false);
    tick("web_search", false);
    tick("web_search");   // the order does not count
    assert.equal(button("儲存").disabled, true);
  },

  async the_save_sends_only_the_changed_groups(){
    await show(withTools());
    tick("send_email");
    tick("old_tool", false);
    [result, answer] = [DONE, planOf(ticked(3, ["web_search", "send_email"]))];
    await press("儲存");
    assert.deepEqual([saves.length, saves[0].plan_id, saves[0].choice, saves[0].changes], [1, "p", "save", { tools: { 3: ["web_search", "send_email"] } }]);
    assert.ok(told.includes("agent-window:done"));
    assert.deepEqual([hint(), button("儲存").disabled], ["存好了。", true]);
    assert.ok(!boxes().some(([name]) => name === "old_tool"));   // the plan is new
    tick("club_posts");
    await press("儲存");
    assert.deepEqual([saves[1].plan_id, saves[1].changes], ["p2", { tools: { 8: ["club_posts"] } }]);
  },

  async during_a_save_nothing_can_be_pressed(){
    await show(withTools({ mine: MINE }));
    let go;
    onSave = () => new Promise(done => { go = done; });
    result = DONE;
    tick("send_email");
    await press("儲存");
    assert.equal(hint(), "儲存中…");
    assert.ok(page.win.querySelectorAll().filter(one => one.tag !== "summary").every(one => one.disabled));
    assert.match(text(), /用在哪幾頁/);   // the window stays as it is
    page.press("Escape");
    assert.ok(!told.includes("agent-window:close"));
    answer = planOf(ticked(3, ["web_search", "old_tool", "send_email"]));
    answer.agent.mine = MINE;
    go();
    await settle();
    assert.equal(hint(), "存好了。");
    assert.equal(button("修改個性").disabled, false);
    assert.equal(saves.length, 1);
  },

  async a_group_that_nobody_knows_says_so_and_changes_only_with_a_tick(){
    await show(withTools({}, { groups: ticked(3, null) }));
    assert.match(text(byClass("group")[0]), /平台沒有寫是哪些。你不勾，就不會動它。你勾了，就只用你勾的。/);
    assert.doesNotMatch(text(byClass("group")[0]), /沒有勾/);
    tick("send_email");
    tick("send_email", false);
    assert.equal(button("儲存").disabled, true);
    tick("club_posts");
    result = DONE;
    await press("儲存");
    assert.deepEqual(saves[0].changes, { tools: { 8: ["club_posts"] } });
  },

  async a_failed_save_keeps_the_ticks(){
    await show(withTools());
    tick("send_email");
    result = { ok: false, code: "no_right", message: "你的帳號不能改這個 agent。什麼都沒有變。", details: { step: "更新 agent", status: 403 }, retry: false, kind: "look" };
    await press("儲存");
    assert.match(text(byClass("failed")[0]), /你的帳號不能改這個 agent。什麼都沒有變。.*403/);
    assert.deepEqual([boxOf("send_email").checked, boxOf("send_email").disabled, button("儲存").disabled], [true, false, false]);
    result = { ...result, code: "network", message: "沒有存進去。", retry: true };
    await press("儲存");
    await press("再試一次");
    assert.deepEqual(saves.map(one => one.plan_id), ["p", "p", "p"]);
  },

  async after_the_old_tools_are_back_the_window_shows_them(){
    await show(withTools());
    tick("send_email");
    result = { ok: false, code: "put_back", message: "沒有換：換了以後它不能聊天，所以放回原來的設定。", details: null, retry: false, kind: "look" };
    answer = planOf(GROUPS);
    await press("儲存");
    assert.match(text(byClass("failed")[0]), /沒有換：換了以後它不能聊天/);
    assert.deepEqual([boxOf("send_email").checked, button("儲存").disabled, hint()], [false, true, "沒有儲存"]);
  },

  async what_the_platform_did_not_do_is_in_the_window(){
    await show(withTools());
    tick("send_email");
    [result, answer] = [{ ...DONE, notes: ["平台沒有存下這些工具：send_email。"] }, planOf(GROUPS)];
    await press("儲存");
    assert.match(text(byClass("right")[0]), /^平台沒有存下這些工具：send_email。/);
  },

  async when_somebody_changed_it_the_student_sees_both(){
    await show(withTools());
    tick("send_email");
    tick("old_tool", false);
    const theirs = planOf(ticked(3, ["web_search", "old_tool", "list_my_tools"]));
    result = { ok: false, code: "platform_moved", message: "…", details: null, retry: false, kind: "look", plan: theirs };
    await press("儲存");
    assert.match(text(), /^剛剛有人改過/);
    const sides = byClass("side").map(text);
    assert.match(sides[0], /^你改的vans-mcp：\n有 send_email\n沒有 old_tool\n沒有 list_my_tools\n其他 1 個一樣/);
    assert.match(sides[1], /^平台上的vans-mcp：\n沒有 send_email\n有 old_tool\n有 list_my_tools\n其他 1 個一樣/);
    assert.deepEqual(buttons(), ["回去繼續改", "用平台上的", "用我改的"]);

    await press("回去繼續改");
    assert.deepEqual([boxOf("send_email").checked, button("儲存").disabled], [true, false]);
    await press("儲存");   // nobody chose yet, so the backend says it again
    assert.equal(saves[1].plan_id, "p");
    [result, answer] = [DONE, planOf(ticked(3, ["web_search", "send_email"]))];
    await press("用我改的");
    assert.deepEqual([saves[2].plan_id, saves[2].changes], ["p2", { tools: { 3: ["web_search", "send_email"] } }]);
    assert.equal(hint(), "存好了。");
  },

  async the_student_can_take_the_version_of_the_platform(){
    await show(withTools());
    tick("send_email");
    result = { ok: false, code: "platform_moved", message: "…", retry: false, kind: "look", plan: planOf(ticked(3, ["list_my_tools"])) };
    await press("儲存");
    await press("用平台上的");
    assert.deepEqual(boxes().filter(([, on]) => on), [["list_my_tools", true]]);
    assert.deepEqual([hint(), button("儲存").disabled, saves.length], ["已經用平台上的設定。", true, 1]);
  },

  async a_window_that_was_open_too_long_sends_again_only_when_nothing_changed(){
    for (const [groups, sent] of [[GROUPS, 2], [ticked(8, ["club_posts"]), 1]]){
      saves.length = 0;
      await show(withTools());
      tick("send_email");
      const old = { ok: false, code: "plan_old", message: "這個視窗開太久了。", retry: false, kind: "look" };
      [result, answer] = [old, planOf(groups)];
      onSave = () => { result = DONE; };
      await press("儲存");
      assert.equal(saves.length, sent);
      assert.equal(/剛剛有人改過/.test(text()), sent === 1);
    }
  },

  async changes_that_are_not_saved_ask_before_the_window_closes(){
    await show(withTools({ mine: MINE }));
    tick("send_email");
    for (const leave of [() => page.press("Escape"), () => button("關閉").onclick(), () => button("修改個性").onclick()]){
      leave();
      assert.match(text(), /^還沒有儲存你改了「出題老師」的設定，還沒有儲存。/);
      assert.deepEqual(buttons(), ["回去繼續改", "不要儲存", "儲存"]);
      await press("回去繼續改");
      assert.deepEqual([boxOf("send_email").checked, hint(), reloads], [true, "有修改，還沒儲存", 0]);
    }
    assert.ok(!told.includes("agent-window:close"));
    button("修改個性").onclick();
    await press("不要儲存");
    assert.deepEqual([address(), reloads], [{ do: "edit", file: "snack" }, 1]);
    await show(withTools());
    tick("send_email");
    page.press("Escape");
    await press("不要儲存");
    assert.equal(told.at(-1), "agent-window:close");
    await show(withTools());
    told.length = 0;
    await press("關閉");   // nothing changed
    assert.ok(told.includes("agent-window:close"));
  },

  async the_question_can_save_first_and_then_the_window_goes_on(){
    for (const [leave, went] of [[() => button("關閉").onclick(), () => told.at(-1) === "agent-window:close"],
                                 [() => button("修改個性").onclick(), () => reloads === 1 && address().do === "edit"]]){
      await show(withTools({ mine: MINE }));
      saves.length = 0;
      tick("send_email");
      leave();
      result = DONE;
      await press("儲存");
      assert.deepEqual(saves.map(one => one.changes), [{ tools: { 3: ["web_search", "old_tool", "send_email"] } }]);
      assert.ok(went());
    }
  },

  async a_save_that_did_not_work_keeps_the_window_open(){
    await show(withTools());
    tick("send_email");
    page.press("Escape");
    result = { ok: false, code: "no_right", message: "你的帳號不能改這個 agent。", details: null, retry: false, kind: "look" };
    await press("儲存");
    assert.match(text(byClass("failed")[0]), /你的帳號不能改/);
    [result, answer] = [DONE, planOf(ticked(3, ["web_search", "old_tool", "send_email"]))];
    await press("儲存");   // this one is not from the question, so the window stays
    assert.equal(hint(), "存好了。");
    tick("club_posts");
    page.press("Escape");
    result = { ...DONE, notes: ["平台沒有存下這些工具：club_posts。"] };
    await press("儲存");
    assert.match(text(), /平台沒有存下這些工具/);   // the student must read it first
    assert.ok(!told.includes("agent-window:close"));
  },

  async after_both_versions_the_window_still_goes_on(){
    for (const [choice, sent, goes] of [["用我改的", 2, true], ["用平台上的", 1, true], ["回去繼續改", 1, false]]){
      await show(withTools());
      saves.length = told.length = 0;
      tick("send_email");
      page.press("Escape");
      result = { ok: false, code: "platform_moved", message: "…", retry: false, kind: "look", plan: planOf(ticked(3, ["list_my_tools"])) };
      await press("儲存");
      assert.match(text(), /^剛剛有人改過/);
      result = DONE;
      await press(choice);
      assert.deepEqual([saves.length, told.includes("agent-window:close")], [sent, goes]);
    }
  },

  // ---------- an MCP without an authorization
  async the_button_goes_to_step_3(){
    const groups = [{ ...GROUPS[0], tools: [], note: "請先做第 3 步授權。", authorize: true }, GROUPS[1]];
    await show(withTools({}, { groups }));
    assert.match(text(byClass("group")[0]), /請先做第 3 步授權。去第 3 步/);
    assert.doesNotMatch(text(byClass("group")[1]), /第 3 步/);
    await press("去第 3 步");
    assert.equal(told.at(-1), "agent-window:step3#3");
    await show(withTools({}, { groups }));
    told.length = 0;
    tick("club_posts");
    result = { ok: false, code: "network", message: "沒有存進去。", details: null, retry: true, kind: "look" };
    await press("儲存");
    assert.equal(button("去第 3 步").disabled, false);   // also after a save
    await press("去第 3 步");
    assert.match(text(), /^還沒有儲存/);
    assert.ok(!told.some(word => word.includes("step3")));
    await press("不要儲存");
    assert.equal(told.at(-1), "agent-window:step3#3");
  },

  async vcstage_brings_the_student_to_the_tool_in_step_3(){
    const run = lists(), done = [];
    const thing = name => ({ focus(){ done.push(`focus ${name}`); }, scrollIntoView(){ done.push(`scroll ${name}`); } });
    const row = { querySelector: what => what === ".authgo" ? thing("link") : null };
    const there = { "set-3": thing("step"), "light-mcp-3": { closest: () => row } };
    page.document.getElementById = id => there[id] || null;
    page.document.body = { children: [] };
    page.sessionStorage.removeItem = () => {};
    page.URL = URL;
    run(`LOCAL_URL = "x"; var goToRow = () => {}, SETTINGS_OPEN = true, openSettings = async () => { opened.push("settings"); SETTINGS_OPEN = true; };
      var from = {}, frame = {src: "http://127.0.0.1:9/#do=agent", contentWindow: from, remove(){}};`);
    const say = data => { page.data = data; run("AGENT_WINDOW = frame"); heard.message({ data, source: page.from, origin: "http://127.0.0.1:9" }); return settle(); };
    await say("agent-window:step3#3");
    assert.deepEqual(done, ["scroll step", "focus link"]);
    assert.equal(run("AGENT_WINDOW"), null);
    run("SETTINGS_OPEN = false; opened.length = 0");   // after F5 the 連線設定 is closed
    await say("agent-window:step3#8");   // step 3 does not have this one
    assert.equal(run("opened.join()"), "settings");
    assert.deepEqual(done.slice(2), ["scroll step"]);
  },

  async after_f5_the_window_follows_its_own_save(){
    await show(withTools());
    onSave = () => new Promise(() => {});
    tick("send_email");
    await press("儲存");
    [found, answer] = [{ answer: null }, planOf(ticked(3, ["web_search", "old_tool", "send_email"]))];   // it is half done on the platform
    onSave = null;
    await open("#do=agent&agent_id=88", page.storage);
    assert.deepEqual([hint(), boxOf("send_email").checked], ["儲存中…", true]);
    found = { answer: { ok: false, code: "network", message: "沒有存進去。", retry: true, kind: "look" } };
    await new Promise(done => setTimeout(done, 1100));
    assert.match(text(byClass("failed")[0]), /沒有存進去。/);
    result = DONE;
    await press("再試一次");
    assert.deepEqual([saves.length, saves[1].plan_id, saves[1].changes], [2, "p", { tools: { 3: ["web_search", "old_tool", "send_email"] } }]);
    assert.equal(hint(), "存好了。");
  },

  async without_an_answer_of_vcstage_the_same_save_is_looked_up(){
    await show(withTools());
    tick("send_email");
    result = null;
    await press("儲存");
    assert.match(text(byClass("failed")[0]), /VCStage 沒有回答/);
    assert.equal(boxOf("send_email").disabled, true);   // 再試一次 is for the same ticks
    [found, answer] = [{ answer: DONE }, planOf(ticked(3, ["web_search", "old_tool", "send_email"]))];
    await press("再試一次");
    assert.deepEqual([saves.length, hint(), boxOf("send_email").disabled], [1, "存好了。", false]);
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
