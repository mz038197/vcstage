// The window of one agent, for tests/test_agent_page.py:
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
const asked = [];        // each provider whose models the window asked for
let lists_of = {};       // the answer for each of them
let holdModels = null;   // a promise: the models wait for it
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
      if (url === "/window/models"){
        const { provider_id } = JSON.parse(body);
        asked.push(provider_id);
        if (holdModels) await holdModels;
        return { ok: true, status: 200, json: async () => lists_of[provider_id] };
      }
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
  about: "別的地方做的。它的個性請到 Agent Builder 改。", notes: [], details: null, to_copy: null, rename: null,
  pages: [], unnamed_pages: [], maybe_pages: [], unloaded_files: [], use_text: "請讓我的網頁用「出題老師」。", mine: [],
  type: "llm", members: null,
};
const show = (changes = {}, hash = "#do=agent&agent_id=88") => {
  answer = { ok: true, do: "agent", plan_id: "p", window: "agent", kind: "look", my_tool: null, agent: { ...AGENT, ...changes } };
  return open(hash);
};
// ---------- the tools
const GROUPS = [
  { mcp_id: 3, name: "vans-mcp", ticked: ["web_search", "old_tool"], note: null, careful: true, details: null, help: false, titles: {},
    tools: [{ name: "list_my_tools", about: "" }, { name: "web_search", about: "上網找資料" }, { name: "send_email", about: "寄信" }] },
  { mcp_id: 8, name: "社團公告板", ticked: [], note: null, careful: false, details: null, help: false, titles: {}, tools: [{ name: "club_posts", about: "" }] },
];
const withTools = (changes = {}, tools = {}) => ({ tools: { groups: GROUPS, note: null, details: null, ...tools }, ...changes });
const ticked = (id, names) => GROUPS.map(one => one.mcp_id === id ? { ...one, ticked: names } : one);
const planOf = (groups, plan_id = "p2") => ({ ...answer, plan_id, agent: { ...AGENT, ...withTools({}, { groups }) } });
const boxOf = name => page.win.all.find(one => one.tag === "label" && one.all[1].children[0].textContent === name).all[0];
const boxes = () => page.win.all.filter(one => one.tag === "label").map(one => [one.all[1].children[0].textContent, one.all[0].checked]);
const tick = (name, on = true) => { boxOf(name).checked = on; boxOf(name).onchange(); };
const unfold = name => byClass("unfold").find(one => one.textContent.startsWith(name));
const folds = () => byClass("unfold").map(one => {
  const body = page.win.all.find(other => other.attributes.id === one.attributes["aria-controls"]);
  assert.equal(one.attributes["aria-expanded"], String(!body.hidden));
  return [one.textContent, !body.hidden];
});
const ask_delete = (changes = {}) => {
  answer = { ok: true, do: "delete", plan_id: "p", window: "delete", kind: "delete", my_tool: null, file: null, elsewhere: true, name: "出題老師",
             platform_name: "quiz_teacher", agent_id: 88, space: { id: 2, name: "Vans測試" }, gone: false, goes_on: false, pages: [], unclear: [],
             unnamed: 0, number: null, is_partner: false, ...changes };
  return open("#do=delete&agent_id=88");
};
const hint = () => page.win.all.find(one => one.attributes.id === "hint").textContent;
const press = async name => { button(name).onclick(); await settle(); await settle(); };
const NOTE = "上次儲存的時候，VCStage 沒有看到結果。這些原來有，現在沒有：old_tool。";
const DONE = { ok: true, name: "出題老師", notes: [], kind: "look" };

// ---------- the provider and the model
const MODEL = { provider_id: 5, model_name: "gpt-5", providers: [{ id: 5, name: "學校的 OpenAI" }, { id: 6, name: "教室的 Ollama" }],
                models: ["gpt-5-mini", "gpt-5"], standard: { can: true, text: "現在是：學校的 OpenAI，gpt-5-mini" }, note: null, details: null };
const withModel = (model = {}, changes = {}) => ({ ...withTools(changes), model: { ...MODEL, ...model } });
const modelPlan = (model, changes, plan_id = "p2") => ({ ...answer, plan_id, agent: { ...AGENT, ...withModel(model, changes) } });
const field = name => page.win.all.find(one => one.attributes.id === name);
const options = name => field(name).all.map(one => `${one.textContent}${one.disabled ? " (x)" : ""}`);
const choose = async (name, value) => { field(name).value = value; field(name).onchange(); await settle(); };
const type = words => { field("model").value = words; field("model").oninput(); };

const text = (element = page.win) => element.textContent;
const byClass = name => page.win.all.filter(one => (one.attributes.class || "").split(" ").includes(name));
const button = name => page.win.querySelectorAll().find(one => one.tag === "button" && one.textContent === name);
const buttons = () => page.win.querySelectorAll().filter(one => one.tag === "button").map(one => one.textContent);
const lamp = () => byClass("light").map(one => one.attributes.class);
const address = () => Object.fromEntries(new URLSearchParams(page.location.hash.replace("#", "")));
const REPAIR = { label: "平台上找不到", text: "它可能被刪掉了。", buttons: [{ text: "重新建立", ask: { do: "send", file: "snack" } }] };
const MINE = [{ text: "修改個性", ask: { do: "edit", file: "snack" } }, { text: "刪除", ask: { do: "delete", file: "snack" } }];

// ---------- agent-window.js: VCStage closes the window
const heard = {};   // what VCStage does with a message of the window
function vcstage(){
  page = {
    console, setTimeout, sessionStorage: { getItem: () => null, removeItem() {}, setItem() {} }, addEventListener(name, run){ heard[name] = run; },
    document: { addEventListener() {}, getElementById: () => null, activeElement: null, body: { children: [] } },
  };
  page.window = page;
  vm.createContext(page);
  for (const file of ["util.js", "agent-window.js"])
    vm.runInContext(fs.readFileSync(path.join(STATIC, "js", file), "utf-8"), page, { filename: file });
  return code => vm.runInContext(code, page);
}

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
    for (const part of ["出題老師", "出選擇題", "編號 88", "用在哪幾頁", "測驗、第二頁", "首頁", "遊戲", "old.js", "可以聊天。", "別的地方做的"])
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
    assert.match(vans, /^vans-mcp · 已勾 2 個日曆、寄信和 Discord 的工具，不會先問你。old_tool現在讀不到web_search上網找資料/);
    assert.match(club, /^社團公告板 · 沒有勾club_posts/);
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

  async a_group_is_folded_until_the_student_opens_it(){
    const fine = [{ ...GROUPS[0], ticked: ["web_search"] }, GROUPS[1]];
    await show(withTools({}, { groups: fine }));
    assert.deepEqual(folds(), [["vans-mcp · 已勾 1 個", false], ["社團公告板 · 沒有勾", false]]);
    unfold("vans-mcp").onclick();
    assert.deepEqual(folds().map(([, isOpen]) => isOpen), [true, false]);
    assert.equal(button("儲存").disabled, true);   // that is no change
    tick("send_email");
    unfold("vans-mcp").onclick();
    assert.deepEqual([folds()[0], boxOf("send_email").checked], [["vans-mcp · 已勾 2 個", false], true]);
    unfold("vans-mcp").onclick();
    [result, answer] = [DONE, planOf([{ ...fine[0], ticked: ["web_search", "send_email"] }, fine[1]])];
    await press("儲存");
    assert.deepEqual(saves[0].changes, { tools: { 3: ["web_search", "send_email"] } });
    assert.deepEqual(folds(), [["vans-mcp · 已勾 2 個", true], ["社團公告板 · 沒有勾", false]]);   // as the student left them
    assert.equal(unfold("vans-mcp").disabled, false);
  },

  async a_failed_save_leaves_the_folds_usable(){
    await show(withTools());
    tick("send_email");
    result = { ok: false, code: "no_right", message: "不行。", details: null, retry: false, kind: "look" };
    await press("儲存");
    assert.equal(unfold("社團公告板").disabled, false);
  },

  async a_group_with_a_problem_is_open(){
    await show(withTools());   // old_tool is ticked, and nobody can read it now
    assert.deepEqual(folds().map(([, isOpen]) => isOpen), [true, false]);
    await show(withTools({}, { groups: [{ ...GROUPS[0], ticked: [] }, { ...GROUPS[1], note: "請先做第 3 步授權。", help: true, authorize: true }] }));
    assert.deepEqual(folds().map(([, isOpen]) => isOpen), [false, true]);
    await show(withTools({}, { groups: [{ ...GROUPS[0], ticked: null }, GROUPS[1]] }));   // there is nothing to do
    assert.deepEqual(folds()[0], ["vans-mcp · 平台沒有寫勾了哪些", false]);
  },

  async a_tool_has_its_chinese_name_wherever_the_student_reads_it(){
    const titles = { web_search: "上網搜尋", send_email: "寄信" }, vans = { ...GROUPS[0], ticked: ["web_search"], titles };
    await show(withTools({}, { groups: [vans, GROUPS[1]] }));
    assert.deepEqual(boxes().map(([name]) => name), ["上網搜尋", "list_my_tools", "寄信", "club_posts"]);
    tick("寄信");
    result = { ok: false, code: "platform_moved", message: "有人改過", details: null, retry: false, kind: "look",
               plan: planOf([{ ...vans, ticked: [] }, GROUPS[1]]) };
    await press("儲存");
    assert.deepEqual(saves[0].changes, { tools: { 3: ["web_search", "send_email"] } });   // the platform gets its own names
    const sides = byClass("side").map(text).join();
    assert.match(sides, /有 上網搜尋/);
    assert.match(sides, /有 寄信/);
    assert.doesNotMatch(sides, /web_search|send_email/);
  },

  // ---------- 刪除 of an agent that this project did not make (delete.js)
  async the_question_says_that_it_is_from_somewhere_else(){
    await ask_delete();
    for (const part of ["要刪掉「出題老師」嗎？", "quiz_teacher（編號 88）", "刪掉就救不回來", "它不是這個專案做的，別人可能在用。"])
      assert.ok(text().includes(part), part);
    assert.doesNotMatch(text(), /Agent 設定會留著/);
    await ask_delete({ elsewhere: false, file: "snack" });
    assert.doesNotMatch(text(), /不是這個專案做的/);
    assert.match(text(), /Agent 設定會留著/);
  },

  async after_the_delete_only_a_changed_file_needs_a_commit(){
    for (const [listed, says] of [[true, "請把 agents.json commit。"], [false, ""]]){
      await ask_delete();
      result = { ok: true, kind: "delete", file: null, listed, name: "出題老師", agent_id: 88, notes: [] };
      vm.runInContext(`send({choice: "delete"})`, page);
      await settle(); await settle();
      assert.match(text(), /平台上的「出題老師」已經刪掉了。/);
      assert.equal(hint(), says);
    }
  },

  async a_half_done_delete_opens_its_two_ways_by_number(){
    for (const [name, want] of [["接回去", "put_back"], ["繼續刪除", undefined]]){
      await ask_delete();
      result = { ok: false, code: "half_deleted", message: "沒有刪掉，但是它現在不能聊天。", details: null, retry: false, kind: "delete", file: null };
      vm.runInContext(`send({choice: "delete"})`, page);
      await settle(); await settle();
      button(name).onclick();
      assert.deepEqual(address(), { do: "delete", agent_id: "88", ...(want ? { want } : {}) });
    }
  },

  async only_a_change_can_be_saved(){
    await show(withTools());
    assert.deepEqual([button("儲存").disabled, hint()], [true, ""]);
    tick("send_email");
    assert.deepEqual([button("儲存").disabled, hint()], [false, "有修改，還沒儲存"]);
    assert.match(text(byClass("group")[0]), /已勾 3 個/);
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
    tick("send_email", false);   // the student does not want it any more
    assert.equal(button("再試一次").disabled, true);
  },

  async after_the_old_tools_are_back_the_window_shows_them(){
    await show(withTools());
    tick("send_email");
    result = { ok: false, code: "put_back", message: "沒有換：換了以後它不能聊天，所以放回原來的設定。", details: null, retry: false, kind: "look" };
    answer = planOf(GROUPS);
    await press("儲存");
    assert.match(text(byClass("failed")[0]), /沒有換：換了以後它不能聊天/);
    assert.deepEqual([boxOf("send_email").checked, button("儲存").disabled, hint()], [false, true, "沒有儲存"]);
    assert.equal(told.at(-1), "agent-window:checked");   // after "done": the light in the list is the one of now
  },

  async settings_that_are_maybe_not_back_are_not_called_unsaved(){
    await show(withTools());
    tick("send_email");
    result = { ok: false, code: "stuck", message: "所以不知道有沒有放回去。", retry: false, kind: "look",
               details: { step: "讀回來核對", status: 200, error_type: null, platform_says: "", missing: "instruction、x_field" } };
    answer = planOf(GROUPS);
    await press("儲存");
    assert.equal(hint(), "");
    assert.match(text(byClass("failed")[0]), /不知道有沒有放回去。.*少了的設定instruction、x_field/);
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
    for (const [groups, sent] of [[GROUPS, 2], [ticked(8, ["club_posts"]), 1], [ticked(3, ["list_my_tools"]), 1]]){   // the student ticks only in 3
      saves.length = 0;
      await show(withTools());
      tick("send_email");
      const old = { ok: false, code: "plan_old", message: "這個視窗開太久了。", retry: false, kind: "look" };
      [result, answer] = [old, planOf(groups)];
      onSave = () => { result = DONE; };
      await press("儲存");
      assert.equal(saves.length, sent);
      assert.equal(/剛剛有人改過/.test(text()), sent === 1);
      assert.deepEqual(saves.at(-1).changes, { tools: { 3: ["web_search", "old_tool", "send_email"] } });
    }
  },

  async a_group_of_somebody_else_is_on_both_sides_as_it_is_now(){
    await show(withTools());
    tick("send_email");
    const theirs = ticked(8, ["club_posts"]);   // the group of the student did not change
    result = { ok: false, code: "platform_moved", message: "…", details: null, retry: false, kind: "look", plan: planOf(theirs) };
    await press("儲存");
    const sides = byClass("side");
    assert.match(text(sides[0]), /^你改的vans-mcp：\n有 send_email\n其他 2 個一樣社團公告板：\n有 club_posts$/);
    assert.match(text(sides[1]), /^平台上的vans-mcp：\n沒有 send_email\n其他 2 個一樣社團公告板：\n有 club_posts$/);
    assert.deepEqual(sides[0].all.filter(one => one.tag === "mark").map(text), ["send_email"]);
    assert.equal(saves.length, 1);
    [result, answer] = [DONE, planOf(theirs)];
    await press("用我改的");
    assert.deepEqual(saves[1].changes, { tools: { 3: ["web_search", "old_tool", "send_email"] } });
  },

  async a_model_of_somebody_else_is_on_both_sides_and_does_not_go_back(){
    await show(withModel());
    tick("send_email");
    const theirs = modelPlan({ provider_id: 6, model_name: "qwen3:8b", models: ["qwen3:8b"] }, {});
    result = { ok: false, code: "platform_moved", message: "…", details: null, retry: false, kind: "look", plan: theirs };
    await press("儲存");
    assert.match(text(), /^剛剛有人改過/);
    for (const side of byClass("side")){
      assert.match(text(side), /模型：\n教室的 Ollama，qwen3:8b/);
      assert.deepEqual(side.all.filter(one => one.tag === "mark").map(text), ["send_email"]);
    }
    assert.doesNotMatch(text(), /gpt-5/);
    assert.equal(saves.length, 1);
    [result, answer] = [DONE, theirs];
    await press("用我改的");
    assert.deepEqual([saves[1].plan_id, Object.keys(saves[1].changes)], ["p2", ["tools"]]);
    assert.equal(field("model").value, "qwen3:8b");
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
    const run = vcstage(), done = [];
    const thing = name => ({ focus(){ done.push(`focus ${name}`); }, scrollIntoView(){ done.push(`scroll ${name}`); } });
    const row = { querySelector: what => what === ".authgo" ? thing("link") : null };
    const there = { "set-3": thing("step"), "light-mcp-3": { closest: () => row } };
    page.document.getElementById = id => there[id] || null;
    page.URL = URL;
    run(`LOCAL_URL = "x"; var opened = [], goToRow = () => {}, SETTINGS_OPEN = true, openSettings = async () => { opened.push("settings"); SETTINGS_OPEN = true; };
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

  // ---------- the provider and the model
  async the_model_comes_before_the_tools_and_shows_what_the_agent_has(){
    await show(withModel());
    assert.deepEqual(byClass("part").map(one => one.all[0].textContent).slice(-2), ["模型", "工具"]);
    assert.equal(text(byClass("model")[0]).includes("模型"), false);   // the title is the only one that the student sees
    assert.equal(field("model").attributes["aria-label"], "模型");
    assert.deepEqual([options("provider"), field("provider").value], [["用 Space 的預設", "學校的 OpenAI", "教室的 Ollama"], "5"]);
    assert.deepEqual([options("model"), field("model").value], [["請選一個 (x)", "gpt-5-mini", "gpt-5"], "gpt-5"]);
    assert.deepEqual([asked, hint(), button("儲存").disabled], [[], "", true]);
    assert.doesNotMatch(text(), /金鑰|網址|現在是/);
  },

  async the_default_says_which_one_it_is(){
    await show(withModel({ provider_id: null, model_name: null, models: null }));
    assert.equal(field("provider").value, "");
    assert.match(text(), /現在是：學校的 OpenAI，gpt-5-mini/);
    assert.equal(field("model"), undefined);
    await show(withModel());
    await choose("provider", "");
    result = DONE;
    await press("儲存");
    assert.deepEqual(saves[0].changes, { model: { provider_id: null, model_name: null } });
  },

  async a_space_without_a_default_cannot_give_it(){
    await show(withModel({ standard: { can: false, text: "這個 Space 沒有預設模型。" } }));
    assert.equal(options("provider")[0], "用 Space 的預設 (x)");
    assert.match(text(), /這個 Space 沒有預設模型。/);
  },

  async another_provider_reads_its_models_and_needs_one_of_them(){
    await show(withModel());
    lists_of = { 6: { ok: true, models: ["qwen3:8b", "gemma3:4b"], details: null } };
    await choose("provider", "6");
    assert.deepEqual([asked, options("model").slice(1), field("model").value], [[6], ["qwen3:8b", "gemma3:4b"], ""]);
    assert.deepEqual([hint(), button("儲存").disabled], ["還沒有選模型", true]);
    page.press("Escape");
    assert.match(text(), /還沒有選模型，所以現在不能儲存。/);
    assert.deepEqual(buttons(), ["回去繼續改", "不要儲存"]);
    await press("回去繼續改");
    await choose("model", "qwen3:8b");
    assert.deepEqual([hint(), button("儲存").disabled], ["有修改，還沒儲存", false]);
    [result, answer] = [DONE, modelPlan({ provider_id: 6, model_name: "qwen3:8b", models: ["qwen3:8b", "gemma3:4b"] })];
    await press("儲存");
    assert.deepEqual(saves[0].changes, { model: { provider_id: 6, model_name: "qwen3:8b" } });
    assert.deepEqual([hint(), field("model").value], ["存好了。", "qwen3:8b"]);
  },

  async the_provider_of_before_brings_its_model_back(){
    await show(withModel());
    lists_of = { 6: { ok: true, models: ["qwen3:8b"], details: null } };
    await choose("provider", "6");
    await choose("provider", "5");
    assert.deepEqual([field("model").value, hint(), asked], ["gpt-5", "", [6]]);
  },

  async a_late_list_is_not_the_list_of_another_provider(){
    await show(withModel());
    let go;
    holdModels = new Promise(done => { go = done; });
    lists_of = { 6: { ok: true, models: ["qwen3:8b"], details: null } };
    await choose("provider", "6");
    assert.match(text(), /讀取中/);
    assert.equal(button("儲存").disabled, true);
    await choose("provider", "5");
    go();
    await settle();
    assert.deepEqual(options("model").slice(1), ["gpt-5-mini", "gpt-5"]);
  },

  async a_name_can_be_typed_only_when_nobody_can_read_the_models(){
    await show(withModel());
    lists_of = { 6: { ok: true, models: null, details: { step: "讀 provider", status: 500 } } };
    await choose("provider", "6");
    assert.deepEqual([field("model").tag, button("儲存").disabled], ["input", true]);
    assert.match(text(), /讀不到有哪些模型，請自己打名字。/);
    assert.equal(field("model").attributes["aria-label"], "模型");
    assert.match(text(field(field("model").attributes["aria-describedby"])), /^讀不到有哪些模型/);   // a screen reader says why
    const input = field("model");
    type("  ");
    assert.equal(button("儲存").disabled, true);
    type(" llama3:8b ");
    assert.equal(field("model"), input);   // the field stays while the student types
    result = DONE;
    await press("儲存");
    assert.deepEqual(saves[0].changes, { model: { provider_id: 6, model_name: "llama3:8b" } });
    await show(withModel({ models: null }));
    assert.deepEqual([field("model").tag, field("model").value], ["input", "gpt-5"]);
  },

  async without_the_providers_only_the_tools_can_change(){
    await show(withModel({ providers: null, models: null, standard: null, note: "現在讀不到這個 Space 有哪些 provider。", details: { step: "讀 provider", status: 403 } }));
    assert.match(text(), /模型現在讀不到這個 Space 有哪些 provider。.*403/);
    assert.equal(field("provider"), undefined);
    tick("send_email");
    result = DONE;
    await press("儲存");
    assert.deepEqual(Object.keys(saves[0].changes), ["tools"]);
    await show({ ...withModel(), tools: { groups: null, note: "VCStage 看不懂它的工具設定。", details: null } });
    assert.match(text(), /VCStage 看不懂它的工具設定。/);   // and the other way
    assert.ok(button("儲存") && field("provider"));
  },

  async something_that_is_gone_has_a_button_to_its_field(){
    const red = what => ({ agent_state: "failed", unhealthy: "它用的不見了，所以不能聊天。", fix: { what, text: `選別的 ${what}` } });
    await show(withModel({ provider_id: 9, model_name: "old", models: null }, red("provider")));
    assert.deepEqual([field("provider").value, options("provider")[1]], ["gone", "原來的不見了，請選一個 (x)"]);
    assert.equal(field("model"), undefined);
    assert.match(text(byClass("bad")[0]), /所以不能聊天。選別的 provider/);
    button("選別的 provider").onclick();
    assert.equal(page.document.activeElement, field("provider"));
    lists_of = { 6: { ok: true, models: ["qwen3:8b"], details: null } };
    await choose("provider", "6");
    await choose("model", "qwen3:8b");
    [result, answer] = [DONE, modelPlan({ provider_id: 6, model_name: "qwen3:8b", models: ["qwen3:8b"] })];
    await press("儲存");
    assert.deepEqual([lamp(), button("選別的 provider")], [["light good lit"], undefined]);

    await show(withModel({ model_name: "old" }, red("model")));
    assert.deepEqual([field("model").value, options("model")[1]], ["old", "old（找不到了）"]);
    button("選別的 model").onclick();
    assert.equal(page.document.activeElement, field("model"));
  },

  async when_somebody_changed_the_model_the_student_sees_both(){
    await show(withModel());
    await choose("model", "gpt-5-mini");
    const theirs = modelPlan({ provider_id: 6, model_name: "qwen3:8b", models: ["qwen3:8b"] });
    result = { ok: false, code: "platform_moved", message: "…", retry: false, kind: "look", plan: theirs };
    await press("儲存");
    assert.deepEqual(byClass("side").map(text), ["你改的模型：\n學校的 OpenAI，gpt-5-mini", "平台上的模型：\n教室的 Ollama，qwen3:8b"]);
    lists_of = { 5: { ok: true, models: MODEL.models, details: null } };
    [result, answer] = [DONE, modelPlan({ model_name: "gpt-5-mini" })];
    await press("用我改的");
    assert.deepEqual([saves[1].plan_id, saves[1].changes], ["p2", { model: { provider_id: 5, model_name: "gpt-5-mini" } }]);
    assert.equal(hint(), "存好了。");
  },

  async a_model_that_somebody_changed_also_shows_when_nobody_can_choose_here(){
    const unread = { providers: null, models: null, standard: null, note: "現在讀不到。" };
    await show(withModel(unread));
    tick("send_email");
    result = { ok: false, code: "platform_moved", message: "…", retry: false, kind: "look", plan: modelPlan({ ...unread, provider_id: null, model_name: null }) };
    await press("儲存");
    for (const side of byClass("side")) assert.match(text(side), /模型：\n用 Space 的預設/);
  },

  async a_change_that_is_not_possible_any_more_is_not_left_out_without_a_word(){
    await show(withModel());
    tick("send_email");
    await choose("model", "gpt-5-mini");
    const theirs = modelPlan({}, { tools: { groups: null, note: "VCStage 看不懂它的工具設定。", details: null } });
    result = { ok: false, code: "platform_moved", message: "…", retry: false, kind: "look", plan: theirs };
    await press("儲存");
    assert.equal(saves.length, 1);
    assert.match(text(), /^剛剛有人改過/);

    await show(withModel());
    lists_of = { 6: { ok: true, models: ["qwen3:8b"], details: null } };
    tick("send_email");
    await choose("provider", "6");
    await choose("model", "qwen3:8b");
    result = { ...result, plan: modelPlan({ providers: MODEL.providers.slice(0, 1) }) };   // the provider went away
    await press("儲存");
    assert.match(text(), /^剛剛有人改過/);
    await press("用平台上的");
    assert.deepEqual([boxOf("send_email").checked, field("model").value, button("儲存").disabled], [false, "gpt-5", true]);
  },

  async a_choice_that_is_not_possible_any_more_is_named_and_the_window_stays(){
    const noTools = { tools: { groups: null, note: "看不懂。", details: null } };
    const cases = [   // what the platform has now, what the window says, and what is still a change of the student
      [modelPlan({}, { tools: { groups: [GROUPS[0]], note: null, details: null } }), "社團公告板：勾 club_posts", { model: { provider_id: 6, model_name: "qwen3:8b" } }],
      [modelPlan({}, noTools), "社團公告板：勾 club_posts", { model: { provider_id: 6, model_name: "qwen3:8b" } }],
      [modelPlan({ providers: MODEL.providers.slice(0, 1) }), "模型：教室的 Ollama，qwen3:8b", { tools: { 8: ["club_posts"] } }],
      [modelPlan({ providers: null, models: null, standard: null, note: "現在讀不到。" }), "模型：教室的 Ollama，qwen3:8b", { tools: { 8: ["club_posts"] } }],
      [modelPlan({ providers: null, models: null, standard: null, note: "現在讀不到。" }, noTools), "模型：教室的 Ollama，qwen3:8b；社團公告板：勾 club_posts", null],
      [{ ...answer, plan_id: "p2", agent: { ...AGENT, tools: null, model: null, type: null } }, "模型：教室的 Ollama，qwen3:8b；社團公告板：勾 club_posts", null],
    ];
    for (const [now, says, left] of cases) for (const code of ["plan_old", "platform_moved"]) for (const from of ["the window", "the question"]){
      saves.length = told.length = 0;
      await show(withModel());
      lists_of = { 6: { ok: true, models: ["qwen3:8b"], details: null } };
      tick("club_posts");
      await choose("provider", "6");
      await choose("model", "qwen3:8b");
      const next = { ...answer, ...now, plan_id: "p2", agent: now.agent };
      result = { ok: false, code, message: "…", retry: false, kind: "look", ...(code === "platform_moved" ? { plan: next } : {}) };
      answer = next;
      if (from === "the question") page.press("Escape");
      await press("儲存");
      assert.ok(text().includes(`現在不能這樣改了，所以沒有儲存：${says}。`), text());
      if (button("用我改的")) await press("用我改的");
      assert.ok(text(byClass("failed")[0]).includes(says));
      assert.doesNotMatch(text(), /平台上已經是這樣了|存好了|剛剛有人改過/);
      assert.ok(!told.includes("agent-window:close"));
      assert.equal(saves.length, 1);
      if (!left) continue;
      assert.match(text(byClass("failed")[0]), /其他改的還沒有儲存，請再按一次「儲存」。/);
      result = DONE;
      await press("儲存");
      assert.deepEqual([saves[1].plan_id, saves[1].changes], ["p2", left]);
    }
  },

  async a_group_that_nobody_can_read_any_more_cannot_lose_its_last_tick(){
    await show(withTools());
    tick("web_search", false);
    tick("old_tool", false);
    result = { ok: false, code: "platform_moved", message: "…", retry: false, kind: "look", plan: planOf(ticked(3, null)) };
    await press("儲存");
    assert.match(text(), /現在不能這樣改了，所以沒有儲存：vans-mcp：不勾 web_search、old_tool。/);
    assert.equal(saves.length, 1);
  },

  // ---------- a save whose end nobody knows (shell/agent_save.py)
  async a_window_says_when_it_opens_what_is_missing_after_an_unknown_end(){
    await show({ ...withTools(), unknown_save: NOTE });
    assert.equal(text(byClass("right")[0]).indexOf(NOTE), 0);
    assert.deepEqual([hint(), button("儲存").disabled], ["", true]);
    tick("send_email");
    [result, answer] = [DONE, planOf(GROUPS)];
    await press("儲存");
    assert.ok(!text().includes(NOTE));   // the new plan does not have it
    await show({ type: null, unknown_save: null });
    assert.doesNotMatch(text(), /null/);
  },

  async a_newer_plan_with_that_note_shows_it_before_anything_else_happens(){
    const mine = { tools: { 3: ["web_search", "old_tool", "send_email"] } };
    for (const code of ["plan_old", "platform_moved"]) for (const from of ["the window", "the question"])
      for (const [groups, title, left] of [
        [ticked(3, ["web_search", "send_email"]), "平台上的設定變了", mine],     // old_tool is gone
        [ticked(3, mine.tools[3]), "出題老師", null],                         // the ticks of the student are there
        [GROUPS, code === "plan_old" ? "出題老師" : "平台上的設定變了", mine]]){   // only something outside of the window is gone
        saves.length = told.length = 0;
        await show(withTools());
        tick("send_email");
        const next = planOf(groups);
        next.agent.unknown_save = NOTE;
        result = { ok: false, code, message: "…", retry: false, kind: "look", ...(code === "platform_moved" ? { plan: next } : {}) };
        answer = next;
        if (from === "the question") page.press("Escape");
        await press("儲存");
        assert.equal(text().indexOf(title), 0, text());
        assert.ok(text().includes(NOTE));
        assert.doesNotMatch(text(), /有人改|存好了/);
        assert.deepEqual([saves.length, told.includes("agent-window:close")], [1, false]);
        if (!left){ assert.equal(button("儲存").disabled, true); continue; }
        [result, answer] = [DONE, planOf(GROUPS)];
        await press(button("用我改的") ? "用我改的" : "儲存");
        assert.deepEqual([saves[1].plan_id, saves[1].changes], ["p2", left]);
      }
  },

  async after_f5_the_default_of_the_space_can_still_be_saved(){
    await show(withModel());
    await choose("provider", "");
    result = null;
    await press("儲存");
    found = { answer: { ok: false, code: "network", message: "沒有存進去。", retry: true, kind: "look" } };
    await open("#do=agent&agent_id=88", page.storage);
    await settle();
    assert.equal(field("provider").value, "");
    result = DONE;
    await press("再試一次");
    assert.deepEqual(saves.at(-1).changes, { model: { provider_id: null, model_name: null } });
    assert.equal(hint(), "存好了。");
  },

  async during_a_save_the_model_is_locked_and_after_f5_it_is_still_there(){
    await show(withModel());
    onSave = () => new Promise(() => {});
    await choose("model", "gpt-5-mini");
    await press("儲存");
    assert.ok(field("provider").disabled && field("model").disabled);
    found = { answer: null };
    await open("#do=agent&agent_id=88", page.storage);
    assert.deepEqual([hint(), field("model").value, field("model").disabled], ["儲存中…", "gpt-5-mini", true]);
    [found, answer] = [{ answer: DONE }, modelPlan({ model_name: "gpt-5-mini" })];
    await new Promise(done => setTimeout(done, 1100));
    assert.deepEqual([hint(), field("model").value, field("model").disabled], ["存好了。", "gpt-5-mini", false]);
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

  async the_window_tells_the_list_after_each_health_check(){
    told.length = 0;
    await show();
    assert.ok(told.includes("agent-window:checked"));
    told.length = 0;
    answer = { ok: false, code: "not_logged_in", message: "請先登入。", details: null, retry: false, file: null };
    await open("#do=agent&agent_id=88");
    assert.ok(!told.includes("agent-window:checked"));
  },

  // ---------- the list has the focus again
  async after_the_window_closes_the_name_has_the_focus(){
    const run = vcstage();
    const name = { id: "who-file:snack", focus(){ page.document.activeElement = this; } };
    page.document.getElementById = id => id === name.id ? name : null;
    page.frame = { remove() {} };
    run(`WINDOW_OPENER = "who-file:snack"; AGENT_WINDOW = frame; var goToRow = () => {}; LOCAL_URL = "x"; closeAgentWindow();`);
    assert.equal(page.document.activeElement, name);
  },
};

let done = false;
process.on("exit", code => { if (!done && code === 0) process.exitCode = 1; });   // a promise that never settles
tests[process.argv[3]]().then(() => { done = true; }, e => { console.error(e); process.exit(1); });
