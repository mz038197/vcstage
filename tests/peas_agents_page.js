// The 確認視窗 with the plans of shell/peas_agents.py, for tests/test_peas_agents_page.py:
// node peas_agents_page.js <shell/static> <test>
// The browser and the server are fakes.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const STATIC = process.argv[2];
const settle = () => new Promise(resolve => setTimeout(resolve, 5));

class Element {
  constructor(tag){
    Object.assign(this, { tag, children: [], attributes: {}, disabled: false, hidden: false, value: "", events: {} });
    this.classList = { toggle() {} };
  }
  setAttribute(name, value){ this.attributes[name] = String(value); }
  addEventListener(name, run){ this.events[name] = run; }
  append(...children){ for (const one of children) this.children.push(typeof one === "object" ? one : { textContent: String(one) }); }
  replaceChildren(...children){ this.children = []; this.append(...children); }
  get textContent(){ return this.children.map(one => one.textContent).join(""); }
  set textContent(text){ this.children = [{ textContent: String(text) }]; }
  get all(){ return this.children.flatMap(one => one instanceof Element ? [one, ...one.all] : []); }
  querySelectorAll(){ return this.all.filter(one => ["button", "summary", "input", "select", "textarea"].includes(one.tag)); }
  contains(one){ return one === this || this.all.includes(one); }
  click(){ clicked = this; }
  focus(){ page.document.activeElement = this; }
}

let clicked = null;        // the chooser of files that opened last
const docsSent = [], docsResults = [];   // what 加檔案 and 刪除 sent, and the answers. An answer can be a promise
let page, plan;            // plan: the answer to the next question for a plan, or a function of its body
const sent = [], told = [], results = [];   // the presses, the words for VCStage, and the answers to the next presses

async function open(hash){
  const win = new Element("div"), kept = {}, listeners = {};
  page = {
    console, setTimeout: (run, ms) => setTimeout(run, ms === 1000 ? 0 : ms), URLSearchParams, Date, Math, JSON, clearTimeout,
    location: { hash, reload() {} },
    sessionStorage: { getItem: key => kept[key] ?? null, setItem: (key, value) => { kept[key] = value; }, removeItem: key => { delete kept[key]; } },
    parent: { postMessage: word => told.push(word) },
    document: { activeElement: null, body: new Element("body"), createElement: tag => new Element(tag),
      getElementById: id => id === "win" ? win : win.all.find(one => (one.id || one.attributes.id) === id),
      addEventListener: (name, run) => { listeners[name] = run; } },
    fetch: async (url, { body }) => {
      if (url.startsWith("/window/docs/")){
        docsSent.push([url, typeof body === "string" ? JSON.parse(body) : body]);
        const answer = await docsResults.shift();
        if (!answer) throw new Error("no answer");
        return { ok: true, status: 200, json: async () => JSON.parse(JSON.stringify(answer)) };
      }
      const given = body && JSON.parse(body);
      if (url === "/window/answer") sent.push(given);
      const data = url === "/window/plan" ? plan : url === "/window/answer" ? results.shift() : { running: null, last: null, request: null };
      return { ok: true, status: 200, json: async () => JSON.parse(JSON.stringify(data)) };
    },
  };
  vm.createContext(page);
  const html = fs.readFileSync(path.join(STATIC, "agent-window", "index.html"), "utf-8");
  for (const [, file] of html.matchAll(/<script src="\/static\/([^"]+)"/g))   // in the order of the page
    vm.runInContext(fs.readFileSync(path.join(STATIC, file), "utf-8"), page, { filename: file });
  page.win = win;
  listeners.DOMContentLoaded();
  await settle(); await settle();
}

const text = () => page.win.textContent;
const field = id => page.document.getElementById(id);
const hint = () => field("hint").textContent;
const button = name => page.win.querySelectorAll().find(one => one.tag === "button" && one.textContent === name);
const press = async name => { assert.equal(button(name).disabled, false, name); button(name).onclick(); await settle(); await settle(); };
const type = (id, words) => { field(id).value = words; field(id).oninput(); field(id).events.input?.(); };
const noAgentBuilder = () => assert.doesNotMatch(text(), /Agent Builder|Space|平台|送出|agents\.json/);

const TEXTS = { name: "船長", purpose: "開船", personality: "你是一位船長。" };
const base = (window, more) => ({ ok: true, source: "peas", plan_id: "p1", window, my_tool: null, file: "captain", name: "船長", ...more });
const CREATE = base("create", { do: "create", kind: "make", file: null, name: "", fields: {}, in_space: [] });
const EDIT = base("edit", { do: "edit", kind: "update", fields: TEXTS, unsent: false, notes: [], in_space: [], number: null, unclear: [],
                            names: [{ name: "船長", pages: ["航海"], maybe: [] }] });
const DELETE = base("peas_delete", { do: "delete", kind: "delete", pages: ["航海"], unclear: [], unnamed: 0, is_partner: true });
const DONE = { ok: true, file: "captain", name: "船長", agent_id: null, app_id: "captain", notes: [] };
const FAILED = { ok: false, details: null, retry: true, file: null };

const AGENT = { name: "船長", purpose: "開船", agent_id: null, file: "captain", agent_state: "ok", unhealthy: null, fix: null, next: null, about: null,
  notes: [], details: null, to_copy: null, rename: null, pages: [], unnamed_pages: [], maybe_pages: [], unloaded_files: [], use_text: null,
  type: "llm", members: null, model: null, tools: null, unknown_save: null, mine: [{ text: "修改個性", ask: { do: "edit", file: "captain" } }] };
const AUTO = { id: null, name: "自動" }, FIRST = { id: "openai@one", name: "one" }, SECOND = { id: "openrouter@x/two", name: "x/two" };
const withModel = (model, more) => base("agent", { do: "agent", kind: "look", agent: { ...AGENT, model: { note: null, ...model } }, ...more });
const options = () => field("model").children.map(one => [one.textContent, one.disabled]);
const pick = value => { field("model").value = value; field("model").onchange(); };
const noProvider = () => { assert.doesNotMatch(text(), /provider|openai|openrouter/); assert.equal(field("provider"), undefined); };
const tools = (on, ...more) => base("agent", { do: "agent", kind: "look", agent: { ...AGENT, tools: { peas: true, note: null, skills: { names: ["check-order"], broken: [], note: null },
  groups: [{ name: "我的工具", note: null, ticks: [{ id: "my_tools", name: "可以用我的工具", about: "", on }, ...more] }] } } });
const tick = () => page.win.all.find(one => one.tag === "input");
const computer = (agreed, files, commands) => { const made = tools(true); made.agent.tools.groups.push({ name: "這台電腦", note: null, warning: { text: "指令可能會刪掉專案外的檔案。", agreed },
  ticks: [{ id: "files", name: "讀寫檔案", about: "", on: files }, { id: "commands", name: "執行指令", about: "", on: commands }] }); return made; };
const boxNamed = name => page.win.all.find(one => one.tag === "label" && one.textContent.startsWith(name)).all.find(one => one.tag === "input");
const mark = (name, on = true) => { const box = boxNamed(name); box.checked = on; box.onchange(); };
const warning = () => page.win.all.find(one => one.attributes.class === "careful");
const skillLine = () => page.win.all.find(one => one.attributes.class === "skills");
const withDocs = (files, note = null) => { const made = tools(true); made.agent.docs = inDocs(files, note); return made; };
const inDocs = (files, note = null) => ({ files, note, add: { kinds: [".pdf", ".txt"], most_bytes: 100, too_large: "檔案太大，一份最多 10 MB" } });
const partNamed = name => page.win.all.find(one => one.attributes.class === "part" && one.children[0].textContent === name);
const docRows = () => partNamed("參考資料").all.filter(one => one.tag === "li").map(one => one.children[0].textContent);
const docsSaid = () => page.win.all.find(one => one.attributes.class === "docsaid").textContent;
const choose = async file => { button("加檔案").onclick(); clicked.files = [file]; clicked.onchange(); await settle(); await settle(); };
const RULES = { name: "班規.txt", reason: null }, NEW = { name: "社團.pdf", reason: null }, FILE = { name: "社團.pdf", size: 50 };
const ADDED = { ok: true, message: "加好了「社團.pdf」。", docs: inDocs([RULES, NEW]) };
const SAME = { ok: false, code: "same_name", message: "已經有「社團.pdf」。要換掉嗎？", docs: inDocs([RULES, NEW]) };
const flip = on => { tick().checked = on; tick().onchange?.(); tick().events.change?.(); };

const tests = {
  async create_has_only_the_three_texts(){
    plan = CREATE;
    await open("#do=create");
    noAgentBuilder();
    assert.ok(!page.win.all.some(one => one.attributes.type === "radio" || one.tag === "select"));
    type("name", "船長"); type("purpose", "開船"); type("personality", "你是一位船長。");
    assert.deepEqual([hint(), button("建立").disabled], ["", false]);
    results.push({ ...DONE, kind: "make" });
    await press("建立");
    assert.deepEqual([sent[0].choice, sent[0].fields], ["make", TEXTS]);
    assert.match(text(), /「船長」建好了/);
    noAgentBuilder();
    assert.ok(told.includes("agent-window:done"));
    await press("和它聊");
    assert.equal(told.at(-1), "agent-window:chat");
  },

  async edit_says_that_the_next_message_uses_it(){
    plan = EDIT;
    await open("#do=edit&file=captain");
    assert.equal(field("name").value, "船長");
    type("name", "老船長");
    assert.match(text(), /有 1 頁還寫著舊名字：航海。儲存後，那些網頁也要改成新名字。/);
    assert.deepEqual([hint(), button("儲存").disabled], ["", false]);
    noAgentBuilder();
    results.push({ ...DONE, name: "老船長", kind: "update" });
    await press("儲存");
    assert.equal(sent[0].fields.name, "老船長");
    assert.match(text(), /「老船長」存好了下一則訊息就用新的內容。/);
    noAgentBuilder();
  },

  async a_file_that_the_coding_agent_changed_is_a_choice(){
    plan = EDIT;
    await open("#do=edit&file=captain");
    type("purpose", "掌舵");
    results.push({ ...FAILED, code: "file_changed", message: "剛剛改過了", retry: false,
                   plan: { ...EDIT, window: "typed", plan_id: "p2", fields: { ...TEXTS, purpose: "找寶藏" } } });
    await press("儲存");
    assert.match(text(), /Coding Agent 剛剛也改了這個 agent/);
    assert.ok(text().includes("掌舵") && text().includes("找寶藏"));
    results.push({ ...DONE, kind: "update" });
    await press("用我打的");
    assert.deepEqual([sent[1].plan_id, sent[1].fields.purpose], ["p2", "掌舵"]);
    assert.match(text(), /存好了/);
  },

  async delete_says_what_goes_and_waits_for_the_student(){
    plan = DELETE;
    await open("#do=delete&file=captain");
    for (const said of ["要刪掉「船長」嗎？", "Agent 設定", "這台電腦上和它的對話", "有 1 頁還在用它：航海", "請換一個人聊"]) assert.ok(text().includes(said), said);
    noAgentBuilder();
    assert.equal(sent.length, 0);
    results.push({ ...DONE, app_id: null, kind: "delete" });
    await press("刪掉它");
    assert.equal(sent[0].choice, "delete");
    assert.match(text(), /「船長」已經刪掉了。.*請把 agents\/ commit。/);
  },

  async a_refused_delete_says_why(){
    plan = { ...FAILED, code: "on_agent_builder", retry: false, message: "「船長」在 Agent Builder 也有，請先換回 Agent Builder。" };
    await open("#do=delete&file=captain");
    assert.match(text(), /現在不能刪除.*請先換回 Agent Builder/);
    assert.equal(button("刪掉它"), undefined);
  },

  async a_failed_delete_can_be_tried_again(){
    plan = DELETE;
    await open("#do=delete&file=captain");
    results.push({ ...FAILED, code: "not_written", message: "刪不了它的對話，所以什麼都沒有刪。", kind: "delete" });
    await press("刪掉它");
    assert.match(text(), /「船長」還沒有刪好.*什麼都沒有刪/);
    await press("再試一次");
    assert.match(text(), /要刪掉「船長」嗎？/);
  },

  // Another tab changed the agent 來源 while this window was open.
  async a_press_for_peas_does_not_go_to_agent_builder(){
    plan = CREATE;
    await open("#do=create");
    type("name", "船長");
    results.push({ ...FAILED, code: "plan_old", message: "太久了", retry: false });
    plan = { ...CREATE, source: undefined, space_id: 2, plan_id: "p2" };
    await press("建立");
    assert.equal(sent.length, 1);   // not sent again
    assert.equal(field("name").value, "船長");
    assert.deepEqual([hint(), button("建立").disabled], ["", false]);
    assert.ok(page.win.all.some(one => one.attributes.type === "radio"));
  },

  async a_press_after_ten_minutes_still_goes_on(){
    plan = CREATE;
    await open("#do=create");
    type("name", "船長");
    results.push({ ...FAILED, code: "plan_old", message: "太久了", retry: false }, { ...DONE, kind: "make" });
    plan = { ...CREATE, plan_id: "p2" };
    await press("建立");
    assert.deepEqual(sent.map(one => one.plan_id), ["p1", "p2"]);
    assert.match(text(), /建好了/);
  },

  async my_tools_is_one_switch(){
    plan = tools(true);
    await open("#do=agent&file=captain");
    assert.match(text(), /我的工具 · 已勾 1 個可以用我的工具/);
    assert.equal(page.win.all.filter(one => one.tag === "input").length, 1);
    noAgentBuilder();
    assert.equal(button("儲存").disabled, true);
    flip(false);
    assert.match(text(), /有修改，還沒儲存/);
    results.push({ ...DONE, kind: "look" });
    plan = tools(false);
    await press("儲存");
    assert.deepEqual([sent[0].choice, sent[0].changes], ["save", { tools: { my_tools: false } }]);
    assert.match(text(), /存好了/);
    assert.ok(tick().checked === false && button("儲存").disabled);
  },

  async a_tick_of_this_computer_shows_its_warning_and_needs_the_agreement(){
    plan = computer(false, false, false);
    await open("#do=agent&file=captain");
    assert.equal(warning().hidden, true);
    mark("執行指令");
    assert.equal(warning().hidden, false);
    assert.match(warning().textContent, /刪掉專案外的檔案.*我看過了，我同意/);
    assert.match(text(), /還沒有同意「這台電腦」的警告/);
    assert.equal(button("儲存").disabled, true);
    page.document.activeElement = null;
    mark("我看過了，我同意");
    results.push({ ...DONE, kind: "look" });
    plan = computer(true, false, true);
    await press("儲存");
    assert.deepEqual(sent[0].changes, { tools: { commands: true, agree: true } });
    assert.equal(warning().hidden, false);   // the warning stays, and nobody asks again
    assert.doesNotMatch(text(), /我看過了/);
    mark("讀寫檔案");
    results.push({ ...DONE, kind: "look" });
    plan = computer(true, true, true);
    await press("儲存");
    assert.deepEqual(sent[1].changes, { tools: { files: true } });
  },

  async an_agreement_without_a_tick_is_not_sent(){
    plan = computer(false, false, false);
    await open("#do=agent&file=captain");
    mark("執行指令"); mark("我看過了，我同意"); mark("執行指令", false);
    assert.equal(warning().hidden, true);
    assert.equal(button("儲存").disabled, true);   // nothing changed
    mark("可以用我的工具", false);
    results.push({ ...DONE, kind: "look" });
    await press("儲存");
    assert.deepEqual(sent[0].changes, { tools: { my_tools: false } });
  },

  async ticks_from_git_show_the_warning_and_the_agreement_alone_can_be_saved(){
    plan = computer(false, true, true);
    await open("#do=agent&file=captain");
    assert.equal(warning().hidden, false);
    mark("可以用我的工具", false);
    assert.equal(button("儲存").disabled, false);   // the other groups do not wait for it
    mark("可以用我的工具");
    mark("我看過了，我同意");
    results.push({ ...FAILED, code: "plan_old", message: "太久了", retry: false }, { ...DONE, kind: "look" });
    plan = { ...computer(false, true, true), plan_id: "p2" };
    await press("儲存");
    assert.deepEqual(sent.map(one => [one.plan_id, one.changes]), [["p1", { tools: { agree: true } }], ["p2", { tools: { agree: true } }]]);
  },

  async a_save_that_did_not_work_keeps_the_switch(){
    plan = tools(true);
    await open("#do=agent&file=captain");
    flip(false);
    results.push({ ...FAILED, code: "not_written", message: "沒有儲存。", kind: "look" });
    await press("儲存");
    assert.ok(text().includes("沒有儲存。") && tick().checked === false);
    results.push({ ...DONE, kind: "look" });
    plan = tools(false);
    await press("再試一次");
    assert.match(text(), /存好了/);
  },

  async a_window_that_was_open_too_long_still_saves_the_switch(){
    plan = tools(true);
    await open("#do=agent&file=captain");
    flip(false);
    results.push({ ...FAILED, code: "plan_old", message: "太久了", retry: false }, { ...DONE, kind: "look" });
    plan = { ...tools(true), plan_id: "p2" };
    await press("儲存");
    assert.deepEqual(sent.map(one => [one.plan_id, one.changes.tools.my_tools]), [["p1", false], ["p2", false]]);
  },

  async a_switch_that_somebody_else_turned_too_is_not_saved_again(){
    plan = tools(true);
    await open("#do=agent&file=captain");
    flip(false);
    results.push({ ...FAILED, code: "plan_old", message: "太久了", retry: false });
    plan = tools(false);
    await press("儲存");
    assert.equal(sent.length, 1);
    assert.match(text(), /已經是這樣了/);
    noAgentBuilder();
  },

  // Another tab changed the agent 來源 while this window was open.
  async a_window_of_the_other_source_shows_the_tools_of_that_source(){
    const there = { ...AGENT, agent_id: 5, tools: { note: null, details: null, groups: [{ mcp_id: 1, name: "vans-mcp", ticked: ["send_mail"],
      tools: [{ name: "send_mail", about: "" }], note: null, help: false, titles: {}, authorize: false, careful: false, details: null }] } };
    for (const [first, then, shows] of [[tools(true), base("agent", { source: undefined, agent: there }), /vans-mcp.*send_mail/],
                                        [base("agent", { source: undefined, agent: there }), tools(true), /可以用我的工具/]]){
      plan = first;
      await open("#do=agent&file=captain");
      flip(!tick().checked);
      results.push({ ...FAILED, code: "plan_old", message: "太久了", retry: false });
      plan = then;
      const before = sent.length;
      await press("儲存");
      assert.equal(sent.length, before + 1);   // not sent to the other source
      assert.match(text(), shows);
    }
  },

  async the_switch_and_the_model_are_saved_with_one_press(){
    const both = (chosen, on) => { const made = tools(on); made.agent.model = { note: null, chosen, open: [FIRST, SECOND] }; return made; };
    plan = both(null, true);
    await open("#do=agent&file=captain");
    pick(SECOND.id);
    flip(false);
    results.push({ ...DONE, kind: "look" });
    plan = both(SECOND.id, false);
    await press("儲存");
    assert.deepEqual(sent[0].changes, { model: { id: SECOND.id }, tools: { my_tools: false } });
    assert.match(text(), /存好了/);
    plan = both("openai@old", true);   // the model is closed, and the student changes only the switch
    plan.agent.model.open = [];
    await open("#do=agent&file=captain");
    flip(false);
    results.push({ ...DONE, kind: "look" });
    await press("儲存");
    assert.deepEqual(sent[1].changes, { tools: { my_tools: false } });
  },

  // With more settings or groups, the student can change one, and somebody else another one.
  async a_choice_between_two_versions_names_both(){
    plan = tools(true, { id: "other", name: "別的", about: "", on: false });
    await open("#do=agent&file=captain");
    flip(false);
    results.push({ ...FAILED, code: "plan_old", message: "太久了", retry: false }, { ...DONE, kind: "look" });
    plan = { ...tools(true, { id: "other", name: "別的", about: "", on: true }), plan_id: "p2" };
    await press("儲存");
    assert.match(text(), /剛剛有人改過.*可以用我的工具：關.*別的：開.*可以用我的工具：開.*別的：開/s);
    noAgentBuilder();
    await press("用我改的");
    assert.deepEqual(sent[1].changes, { tools: { my_tools: false } });
  },

  // docs/adr/0014: a ticked tool runs without a question, so the student reads the warning before 儲存.
  async the_groups_are_folded_and_a_missing_agreement_opens_its_group(){
    const folds = () => page.win.all.filter(one => (one.attributes.class || "") === "unfold").map(one => [one.textContent, one.attributes["aria-expanded"]]);
    plan = computer(true, true, false);
    await open("#do=agent&file=captain");
    assert.deepEqual(folds(), [["我的工具 · 已勾 1 個", "false"], ["這台電腦 · 已勾 1 個", "false"]]);
    mark("執行指令");
    assert.equal(folds()[1][0], "這台電腦 · 已勾 2 個");
    plan = computer(false, true, false);   // the tick came with git
    await open("#do=agent&file=captain");
    assert.deepEqual(folds().map(([, isOpen]) => isOpen), ["false", "true"]);
    plan = tools(true);
    plan.agent.tools.groups[0].note = "這次接不上「我的工具」。";
    await open("#do=agent&file=captain");
    assert.equal(folds()[0][1], "true");
  },

  async a_tick_with_a_warning_shows_it_also_together_with_other_ticks(){
    const one = (id, warning, on = false) => ({ id, name: id, about: "", warning, on });
    plan = tools(true, one("search", null), one("mail", "寄出去就收不回來。"), one("see", "日曆會送給模型。"), one("find", "日曆會送給模型。"), one("old", "早就勾了。", true));
    await open("#do=agent&file=captain");
    const box = name => page.win.all.filter(it => it.tag === "input")[["my_tools", "search", "mail", "see", "find", "old"].indexOf(name)];
    const set = (name, on) => { box(name).checked = on; box(name).onchange(); };
    const warnings = () => page.win.all.filter(it => it.attributes.class === "careful" && !it.hidden).map(it => it.textContent);
    assert.deepEqual(warnings(), []);
    set("search", true);
    assert.deepEqual(warnings(), []);
    set("mail", true); set("see", true); set("find", true);
    assert.deepEqual(warnings(), ["寄出去就收不回來。", "日曆會送給模型。"]);   // each one time
    set("mail", false); set("old", false); set("old", true);
    assert.deepEqual(warnings(), ["日曆會送給模型。"]);
    results.push({ ...FAILED, code: "plan_old", message: "太久了", retry: false }, { ...FAILED, code: "not_written", message: "沒有儲存。", kind: "look" });
    plan = { ...plan, plan_id: "p2" };
    await press("儲存");
    assert.deepEqual(sent.at(-1).changes, { tools: { search: true, see: true, find: true } });
    assert.deepEqual(warnings(), ["日曆會送給模型。"]);   // the ticks came back into a newer window, all at once
  },

  async tools_that_do_not_connect_and_choices_that_nobody_can_read_say_so(){
    plan = tools(true);
    plan.agent.tools.groups[0].note = "這次接不上「我的工具」。請再執行 uv run app。";
    await open("#do=agent&file=captain");
    assert.match(text(), /接不上「我的工具」/);
    plan = tools(true);
    plan.agent.tools = { ...plan.agent.tools, groups: null, note: "agents/captain.peas.json 不是正確的 JSON。" };
    await open("#do=agent&file=captain");
    assert.match(text(), /不是正確的 JSON/);
    assert.equal(button("儲存"), undefined);
    assert.equal(skillLine().textContent, "Skill：check-order");   // two problems do not mix
  },

  // docs/adr/0019: all agents have the same Skills, so the student changes nothing here.
  async the_skill_line_names_the_skills_and_why_one_is_broken(){
    const shows = async skills => { plan = tools(true); plan.agent.tools.skills = skills; await open("#do=agent&file=captain"); return skillLine().textContent; };
    const broken = [{ name: "old", reason: "打不開 SKILL.md" }, { name: "x", reason: "資料夾裡沒有 SKILL.md" }];
    assert.equal(await shows({ names: ["be-a-manager", "check-order"], broken: [], note: null }), "Skill：be-a-manager、check-order");
    assert.equal(await shows({ names: ["check-order"], broken, note: null }),
                 "Skill：check-order；old 不能用：打不開 SKILL.md；x 不能用：資料夾裡沒有 SKILL.md");
    assert.equal(await shows({ names: [], broken: broken.slice(0, 1), note: null }), "Skill：old 不能用：打不開 SKILL.md");
    assert.equal(await shows({ names: [], broken: [], note: "還沒有，可以放在 .peas/skills/" }), "Skill：還沒有，可以放在 .peas/skills/");
    assert.equal(page.win.all.filter(one => one.tag === "input").length, 1);   // no tick of its own
    assert.equal(page.win.all.filter(one => one.attributes.role === "group").length, 1);   // and no group
    const all = page.win.all, group = all.findIndex(one => one.attributes.role === "group");
    assert.ok(all.indexOf(skillLine()) < group);   // the groups are long, and the student sees the line without a scroll
    noAgentBuilder();
  },

  async the_skill_line_is_only_text(){
    const bad = "<img src=x onerror=alert(1)>";
    plan = tools(true);
    plan.agent.tools.skills = { names: [bad], broken: [{ name: bad, reason: bad }], note: null };
    await open("#do=agent&file=captain");
    assert.equal(skillLine().textContent, `Skill：${bad}；${bad} 不能用：${bad}`);
    assert.ok(!page.win.all.some(one => one.tag === "img" || "innerHTML" in one));
  },

  async a_skill_that_changed_is_no_change_to_save(){
    plan = tools(true);
    await open("#do=agent&file=captain");
    assert.deepEqual([button("儲存").disabled, hint()], [true, ""]);
    flip(false);
    results.push({ ...FAILED, code: "plan_old", message: "太久了", retry: false }, { ...DONE, kind: "look" });
    plan = { ...tools(true), plan_id: "p2" };
    plan.agent.tools.skills = { names: ["new-one"], broken: [], note: null };
    await press("儲存");   // nobody asks which version counts
    assert.deepEqual(sent.map(one => [one.plan_id, one.changes]), [["p1", { tools: { my_tools: false } }], ["p2", { tools: { my_tools: false } }]]);
    assert.equal(skillLine().textContent, "Skill：new-one");
  },

  // docs/adr/0020: all agents have the same 參考資料, in a part of their own.
  async the_reference_files_are_a_part_of_their_own(){
    const works = { name: "班規.txt", reason: null }, broken = { name: "舊的.txt", reason: "不是 UTF-8，請用 UTF-8 重新存檔" };
    const shows = async (...given) => { plan = withDocs(...given); await open("#do=agent&file=captain"); return docRows(); };
    assert.deepEqual(await shows([works, broken]), ["班規.txt", "舊的.txt 不能用：不是 UTF-8，請用 UTF-8 重新存檔"]);
    const docs = partNamed("參考資料"), other = partNamed("工具");
    assert.ok(!docs.all.some(one => one.tag === "input"));   // no tick
    assert.ok(!other.contains(docs) && !docs.contains(other));
    assert.ok(page.win.all.indexOf(docs) < page.win.all.indexOf(other));   // the tools are long, and the student sees it without a scroll
    noAgentBuilder();
    assert.deepEqual(await shows([broken]), ["舊的.txt 不能用：不是 UTF-8，請用 UTF-8 重新存檔"]);
    assert.deepEqual(await shows([], "還沒有，可以放在 .peas/docs/"), []);
    assert.equal(partNamed("參考資料").textContent,
      "參考資料還沒有，可以放在 .peas/docs/加檔案檔案會進 git，內容會送到模型。不要放個人資料。");
  },

  async the_reference_files_are_only_text(){
    const bad = "<img src=x onerror=alert(1)>.txt";
    plan = withDocs([{ name: bad, reason: null }, { name: bad, reason: bad }]);
    await open("#do=agent&file=captain");
    assert.deepEqual(docRows(), [bad, `${bad} 不能用：${bad}`]);
    assert.ok(!page.win.all.some(one => one.tag === "img" || "innerHTML" in one));
  },

  async the_reference_files_stay_when_nobody_can_read_the_ticks(){
    plan = withDocs([{ name: "班規.txt", reason: null }]);
    plan.agent.tools = { ...plan.agent.tools, groups: null, note: "agents/captain.peas.json 不是正確的 JSON。" };
    await open("#do=agent&file=captain");
    assert.equal(button("儲存"), undefined);
    assert.deepEqual(docRows(), ["班規.txt"]);
  },

  async an_agent_without_reference_files_in_its_plan_does_not_show_them(){
    plan = tools(true);   // as the plan of an agent of Agent Builder
    await open("#do=agent&file=captain");
    assert.doesNotMatch(text(), /參考資料/);
  },

  async a_reference_file_that_changed_is_no_change_to_save(){
    plan = withDocs([{ name: "班規.txt", reason: null }]);
    await open("#do=agent&file=captain");
    assert.deepEqual([button("儲存").disabled, hint()], [true, ""]);
    flip(false);
    results.push({ ...FAILED, code: "plan_old", message: "太久了", retry: false }, { ...DONE, kind: "look" });
    plan = { ...withDocs([{ name: "新的.md", reason: null }]), plan_id: "p2" };
    await press("儲存");   // nobody asks which version counts
    assert.deepEqual(sent.map(one => [one.plan_id, one.changes]), [["p1", { tools: { my_tools: false } }], ["p2", { tools: { my_tools: false } }]]);
    assert.deepEqual(docRows(), ["新的.md"]);
  },

  async a_file_that_the_student_adds_counts_at_once_and_keeps_the_changes(){
    plan = withDocs([RULES]);
    await open("#do=agent&file=captain");
    button("加檔案").onclick();
    assert.equal(clicked.attributes.accept, ".pdf,.txt");
    flip(false);
    let answer;
    docsResults.push(new Promise(done => { answer = done; }));
    await choose(FILE);
    assert.equal(docsSaid(), "正在檢查「社團.pdf」…");
    assert.deepEqual([button("加檔案").disabled, button("刪除").disabled, button("儲存").disabled], [true, true, false]);
    answer(ADDED);
    await settle(); await settle();
    assert.deepEqual([docRows(), docsSaid()], [["班規.txt", "社團.pdf"], "加好了「社團.pdf」。"]);
    assert.deepEqual([docsSent.length, docsSent[0][0], docsSent[0][1].name], [1, "/window/docs/add?" + new URLSearchParams({ name: "社團.pdf" }), "社團.pdf"]);
    assert.deepEqual([button("加檔案").disabled, tick().checked, hint(), sent.length], [false, false, "有修改，還沒儲存", 0]);
  },

  async a_file_that_nobody_can_use_shows_the_reason(){
    plan = withDocs([RULES]);
    await open("#do=agent&file=captain");
    docsResults.push({ ok: false, code: "not_usable", message: "「社團.pdf」不能用：裡面沒有文字，可能是掃描的。", docs: inDocs([RULES]) });
    await choose(FILE);
    assert.deepEqual([docRows(), docsSaid()], [["班規.txt"], "「社團.pdf」不能用：裡面沒有文字，可能是掃描的。"]);
    await choose({ name: "大.pdf", size: 101 });
    assert.equal(docsSaid(), "「大.pdf」不能用：檔案太大，一份最多 10 MB。");
    assert.equal(docsSent.length, 1);   // the large one does not leave the browser
    docsResults.push(null);
    await choose(FILE);
    assert.match(docsSaid(), /VCStage 沒有回答/);
    assert.equal(button("加檔案").disabled, false);
  },

  async a_file_with_the_same_name_asks_first(){
    plan = withDocs([RULES, NEW]);
    await open("#do=agent&file=captain");
    flip(false);
    docsResults.push(SAME);
    await choose(FILE);
    assert.match(text(), /已經有「社團.pdf」。要換掉嗎？/);
    await press("取消");
    assert.deepEqual([docsSent.length, docRows(), tick().checked, button("儲存").disabled], [1, ["班規.txt", "社團.pdf"], false, false]);
    docsResults.push(SAME, { ...ADDED, message: "換掉了「社團.pdf」。" });
    await choose(FILE);
    await press("換掉");
    assert.equal(docsSent[2][0], "/window/docs/add?" + new URLSearchParams({ name: "社團.pdf", replace: "true" }));
    assert.deepEqual([docsSaid(), tick().checked, hint()], ["換掉了「社團.pdf」。", false, "有修改，還沒儲存"]);
  },

  async the_question_for_the_same_name_does_not_hide_another_one(){
    plan = withDocs([RULES, NEW]);
    await open("#do=agent&file=captain");
    flip(false);
    let answer;
    docsResults.push(new Promise(done => { answer = done; }));
    await choose(FILE);
    await press("關閉");
    assert.match(text(), /還沒有儲存/);
    answer(SAME);
    await settle(); await settle();
    assert.match(text(), /還沒有儲存/);
    await press("回去繼續改");
    assert.equal(docsSaid(), "已經有「社團.pdf」，還沒有換掉。請再加一次。");
  },

  async a_delete_asks_first(){
    plan = withDocs([RULES]);
    await open("#do=agent&file=captain");
    await press("刪除");
    assert.match(text(), /要刪除「班規.txt」嗎？/);
    await press("取消");
    assert.deepEqual([docsSent.length, docRows()], [0, ["班規.txt"]]);
    docsResults.push({ ok: true, message: "刪掉了「班規.txt」。", docs: inDocs([], "還沒有，可以放在 .peas/docs/") });
    await press("刪除");
    await press("刪除");   // the one of the question
    assert.deepEqual(docsSent, [["/window/docs/delete", { name: "班規.txt" }]]);
    assert.deepEqual([docRows(), docsSaid()], [[], "刪掉了「班規.txt」。"]);
    assert.match(partNamed("參考資料").textContent, /還沒有，可以放在/);
  },

  async the_mock_mode_says_that_the_reference_files_are_real(){
    plan = withDocs([RULES]);
    await open("#do=agent&file=captain&mock=1");
    assert.match(text(), /模擬模式：不會真的改 agent。參考資料會真的加和刪除。/);
    plan = CREATE;
    await open("#do=create&mock=1");
    assert.match(text(), /模擬模式：不會真的建立，也不會改檔案。/);
  },

  async with_auto_there_is_only_auto(){
    plan = withModel({ chosen: null, open: [AUTO] });
    await open("#do=agent&file=captain");
    assert.deepEqual(options(), [["自動", false]]);
    assert.equal(hint(), "");
    assert.equal(text().split("模型").length, 2);   // the title is the only one that the student sees
    assert.equal(field("model").attributes["aria-label"], "模型");
    assert.equal(button("儲存").disabled, true);
    noAgentBuilder(); noProvider();
  },

  async the_student_chooses_an_open_model(){
    plan = withModel({ chosen: null, open: [FIRST, SECOND] });
    await open("#do=agent&file=captain");
    assert.deepEqual(options(), [["還沒有選，現在用 one", true], ["one", false], ["x/two", false]]);
    noProvider();
    pick(SECOND.id);
    assert.match(text(), /有修改，還沒儲存/);
    results.push({ ...DONE, kind: "look" });
    plan = withModel({ chosen: SECOND.id, open: [FIRST, SECOND] }, { plan_id: "p2" });
    await press("儲存");
    assert.deepEqual([sent[0].plan_id, sent[0].choice, sent[0].changes], ["p1", "save", { model: { id: SECOND.id } }]);
    assert.match(text(), /存好了。/);
    assert.deepEqual([field("model").value, options().length], [SECOND.id, 2]);
    noAgentBuilder(); noProvider();
  },

  async a_model_that_is_closed_asks_for_another_one(){
    plan = withModel({ chosen: "openai@old", open: [AUTO] });
    await open("#do=agent&file=captain");
    assert.deepEqual(options(), [["請重選一個", true], ["自動", false]]);
    assert.match(text(), /你選的模型這堂課沒有開放/);
    assert.doesNotMatch(text(), /old/);
    assert.equal(button("儲存").disabled, true);
    pick("");
    results.push({ ...DONE, kind: "look" });
    plan = withModel({ chosen: null, open: [AUTO] });
    await press("儲存");
    assert.deepEqual(sent[0].changes, { model: { id: null } });
    assert.doesNotMatch(text(), /沒有開放/);
  },

  async without_a_list_the_window_has_the_reason_and_no_choice(){
    plan = withModel({ chosen: "openai@old", open: [], note: "連不到 router。你之前選的模型沒有改變。" });
    await open("#do=agent&file=captain");
    assert.match(text(), /模型.*連不到 router。你之前選的模型沒有改變。/);
    assert.equal(field("model"), undefined);
    assert.equal(button("儲存"), undefined);
    assert.doesNotMatch(text(), /old/);
    noAgentBuilder();
  },

  async a_choice_of_somebody_else_is_a_question(){
    plan = withModel({ chosen: null, open: [FIRST, SECOND] });
    await open("#do=agent&file=captain");
    pick(FIRST.id);
    results.push({ ...FAILED, code: "choices_changed", message: "剛剛有人改過", retry: false,
                   plan: withModel({ chosen: SECOND.id, open: [FIRST, SECOND] }, { plan_id: "p2" }) });
    await press("儲存");
    assert.match(text(), /剛剛有人改過.*你改的模型：\none.*專案裡的模型：\nx\/two/s);
    noAgentBuilder(); noProvider();
    results.push({ ...DONE, kind: "look" });
    await press("用我改的");
    assert.deepEqual([sent[1].plan_id, sent[1].changes], ["p2", { model: { id: FIRST.id } }]);
  },

  async a_choice_that_the_teacher_closed_meanwhile_is_not_saved(){
    plan = withModel({ chosen: null, open: [FIRST, SECOND] });
    await open("#do=agent&file=captain");
    pick(SECOND.id);
    results.push({ ...FAILED, code: "plan_old", message: "太久了", retry: false });
    plan = withModel({ chosen: null, open: [FIRST] }, { plan_id: "p2" });
    await press("儲存");
    assert.equal(sent.length, 1);
    assert.match(text(), /現在不能這樣改了，所以沒有儲存/);
    assert.deepEqual(options(), [["還沒有選，現在用 one", true], ["one", false]]);
    noProvider();
  },

  async the_window_of_an_agent_has_no_number_and_no_space(){
    const agent = { name: "船長", purpose: "開船", agent_id: null, file: "captain", agent_state: "ok", unhealthy: null, fix: null, next: null, about: null,
      notes: [], details: null, to_copy: null, rename: null, pages: [{ file: "sea.html", title: "航海" }], unnamed_pages: [], maybe_pages: [], unloaded_files: [],
      use_text: "請讓我的網頁用「船長」。", type: null, members: null, tools: null, model: null, unknown_save: null,
      mine: [{ text: "修改個性", ask: { do: "edit", file: "captain" } }, { text: "刪除", ask: { do: "delete", file: "captain" } }] };
    plan = base("agent", { do: "agent", kind: "look", agent });
    await open("#do=agent&file=captain");
    for (const said of ["船長", "開船", "正常", "航海"]) assert.ok(text().includes(said), said);
    assert.doesNotMatch(text(), /編號/);
    noAgentBuilder();
    button("刪除").onclick();
    assert.equal(new URLSearchParams(String(page.location.hash)).get("do"), "delete");
  },
};

let done = false;
process.on("exit", code => { if (!done && code === 0) process.exitCode = 1; });   // a promise that never settles
tests[process.argv[3]]().then(() => { done = true; process.exit(0); }, e => { console.error(e); process.exit(1); });
