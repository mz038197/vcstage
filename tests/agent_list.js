// The one list of step 2, for tests/test_agent_list_page.py: node agent_list.js <shell/static/js> <test>
// The browser and the server are fakes. A row has the same fields as in shell/project_agents_list.py (Row.shown).
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const settle = () => new Promise(resolve => setTimeout(resolve, 5));
const boxes = {}, listeners = {}, answers = { "/api/chat/partner": { partner: null, agents: [] }, "/api/status": { logged_in: true, space_id: "2", app_id: "", email: "", base_url: "",
    source: { id: "agent_builder", features: ["login", "space", "agent_list", "tool_links"], problem: null, closed: {} } },
  "/api/oauth_links": { mcp: [], api: [] } }, asked = [], posted = [], kept = {};
let refuse = null;   // the answer to the next POST: {status, data}

const rect = { top: 0, bottom: 0, left: 0, width: 0, height: 0 };
const element = id => ({
  id, innerHTML: "", textContent: "", hidden: false, dataset: {}, style: {}, scrollTop: 0, offsetWidth: 1, offsetHeight: 0, children: [],
  classList: { add() {}, remove() {}, toggle() {} }, contains: () => false, closest: () => null, querySelector: () => null, querySelectorAll: () => [],
  addEventListener() {}, getBoundingClientRect: () => rect, scrollIntoView() {}, before() {}, replaceChildren() {}, focus() { page.document.activeElement = this; },
});
const page = {
  console, Date, setTimeout, clearTimeout, innerHeight: 900, URL, URLSearchParams,
  localStorage: { getItem: key => kept[key] ?? null, setItem: (key, value) => { kept[key] = value; } },
  sessionStorage: { getItem: () => null, setItem() {}, removeItem() {} },
  addEventListener: (name, run) => { (listeners[name] ??= []).push(run); },
  ResizeObserver: class { observe() {} },
  document: {
    hidden: false, body: element("body"), activeElement: null, getAnimations: () => [], addEventListener() {}, querySelectorAll: () => [],
    getElementById: id => (boxes[id] ??= element(id)), createElement: () => element(),
  },
  fetch: async (url, { method, body }) => {
    if (method === "POST"){
      posted.push([url, JSON.parse(body)]);
      const { status, data } = refuse || { status: 200, data: { ok: true } };
      refuse = null;
      return { ok: status < 400, status, json: async () => data };
    }
    asked.push(url);
    const key = url.split("?")[0], given = answers[key] ?? {};
    return { ok: (given.status ?? 200) < 400, status: given.status ?? 200, json: async () => given.data ?? given };
  },
};
page.window = page;
page.document.activeElement = page.document.body;
if (process.argv[3] === "a_fold_of_before_counts") kept.foldAgents = "0";
vm.createContext(page);
const html = fs.readFileSync(path.join(process.argv[2], "..", "index.html"), "utf-8");
for (const [, file] of html.matchAll(/<script src="\/static\/([^"]+)"/g))   // in the order of the page
  if (!file.endsWith("main.js")) vm.runInContext(fs.readFileSync(path.join(process.argv[2], "..", file), "utf-8"), page, { filename: file });
const run = code => vm.runInContext(code, page);
run(`STATUS = {logged_in: true, space_id: "2", app_id: "", email: "", base_url: ""}; SETTINGS_OPEN = true; SET.spaces = []; SET.auth = {mcp: [], api: []};
     onLoginChanged = () => {}; var opened = []; openAgentWindow = (...given) => { opened.push(given); };`);

const ROW = {
  file: null, name: "quiz_teacher", purpose: "出選擇題", agent_id: 88, app_id: 1088, state: "ready", agent_state: "ok", label: "", text: "", notes: [],
  details: null, can_chat: true, other_project: false, platform_name: null, listed: false, in_space: true, place: 88, pages: [], unnamed_pages: [],
  maybe_pages: [], unloaded_files: [], rename: null, buttons: [], to_copy: null, made_by_agent: false,
};
const row = (more = {}) => ({ ...ROW, ...more });
const mine = (file, more = {}) => row({ file, name: `我的 ${file}`, in_space: false, listed: true, agent_id: 104, app_id: 90, state: "latest", ...more });
const many = (n, more = {}) => Array.from({ length: n }, (_, i) => row({ agent_id: i + 1, app_id: i + 1001, name: `agent_${i + 1}`, purpose: "", ...more }));
const answer = (agents, more = {}) => ({ agents, note: null, details: null, limits: [], error: null, no_answer: false, needed: null, request: null,
  window: { url: "http://127.0.0.1:9/", problem: null, made: null }, pages: { unnamed: null, unclear: null, unreadable: [] }, ...more });
const dark = rows => rows.map(one => ({ ...one, agent_state: null }));

// The platform gives these rows. The files alone know no light.
async function show(agents, more = {}, query = ""){
  answers["/api/project-agents"] = answer(dark(agents));
  answers["/api/project-agents/check"] = answer(agents, more);
  await run(`loadProjectAgents(${JSON.stringify(query)})`);
  await settle();
}
const list = () => boxes["project-agents"].innerHTML;
const plain = html => html.replace(/<[^>]+>/g, " ").replace(/&hellip;/g, "…").replace(/\s+/g, " ").trim();
const rowsOf = () => [...list().matchAll(/<li data-row="([^"]*)"[^>]*>(.*?)<\/li>/gs)].map(([, key, body]) => ({ key, body, words: plain(body) }));
const title = () => plain(list().match(/<button[^>]*id="fold-agents".*?<\/button>/s)[0]);
const lamp = body => body.match(/class="light ([^"]*)"[^>]*aria-label="([^"]*)"/).slice(1);
const buttonsOf = body => [...body.matchAll(/<button([^>]*)>(.*?)<\/button>/gs)].map(([, attributes, text]) => ({ attributes, text: plain(text) }));
const press = (body, n) => run(buttonsOf(body)[n].attributes.match(/onclick="([^"]*)"/)[1].replaceAll("&quot;", '"').replaceAll("&#39;", "'"));
const opened = () => JSON.parse(run("JSON.stringify(opened.splice(0))"));

const tests = {
  async an_app_without_an_agent_stays_in_the_menu_but_cannot_be_chosen(){
    const text = "現在不能聊天：『quiz_teacher』還沒有接上 agent。請換一個 agent，或請老師檢查 Agent Builder 的設定。";
    run('PARTNER.agents = [{name: "quiz_teacher", app_id: 1088}, {name: "other", app_id: 90}]');
    await show([row({listed: true, in_space: false, agent_id: null, can_chat: false, state: "no_parent", agent_state: "failed", text})]);
    assert.equal(rowsOf()[0].words, "quiz_teacher 查看");
    const [bad, good] = buttonsOf(boxes.whobar.innerHTML).filter(item => item.attributes.includes("menuitemradio"));
    assert.match(bad.attributes, /aria-disabled="true"/);
    assert.doesNotMatch(bad.attributes, /onclick/);
    assert.ok(bad.text.includes(text));
    assert.match(good.attributes, /onclick="talkTo/);
  },

  // ---------- one row
  async a_row_has_a_light_the_name_the_pages_and_one_button(){
    const pages = [{ file: "a.html", title: "一" }, { file: "b.html", title: "二" }];
    await show([row({ pages, unnamed_pages: [{ file: "b.html", title: "二" }, { file: "c.html", title: "三" }], notes: ["說明"], label: "標籤", text: "文字" }), row({ agent_id: 89, app_id: 1089, name: "nobody" })]);
    assert.deepEqual(rowsOf().map(one => one.words), ["quiz_teacher 用在 3 頁 和它聊", "nobody 和它聊"]);   // no purpose, no tag
  },

  async a_row_says_that_an_agent_made_it(){
    await show([mine("japan", { name: "日本", made_by_agent: true }), mine("snack")]);
    assert.deepEqual(rowsOf().map(one => one.words), ["日本 · 由 agent 建立 和它聊", "我的 snack 和它聊"]);
    assert.equal(buttonsOf(rowsOf()[0].body)[0].text, "日本");   // the button has only the name
  },

  async each_state_has_its_light_and_its_button(){
    await show([row(), row({ agent_id: 89, app_id: 1089, agent_state: "failed" }), row({ agent_id: 90, app_id: null, agent_state: "not_ready" }), row({ agent_id: 91, app_id: 1091, agent_state: null })]);
    const rows = rowsOf().map(({ body }) => [...lamp(body), buttonsOf(body)[1].text]);
    assert.deepEqual(rows, [["good lit", "正常", "和它聊"], ["red", "失敗", "查看"], ["gray", "還沒好", "查看"], ["off", "現在讀不到", "查看"]]);
  },

  async a_screen_reader_hears_the_state_and_the_name(){
    await show([row(), row({ agent_id: 89, app_id: 1089, name: "<b>壞的</b>", agent_state: "failed" })]);
    const [good, bad] = rowsOf().map(one => buttonsOf(one.body));
    assert.match(good[0].attributes, /aria-describedby="light-space:88\/1088"/);
    assert.match(good[1].attributes, /aria-label="和它聊 quiz_teacher"/);
    assert.match(bad[1].attributes, /aria-label="查看 &lt;b&gt;壞的&lt;\/b&gt;"/);
    assert.ok(!list().includes("<b>壞的"));   // other people wrote it
  },

  async the_keyboard_stops_two_times_on_a_green_row_and_one_time_on_the_others(){
    await show(["ok", "failed", "not_ready", null].map((agent_state, i) => row({ agent_id: i, app_id: i + 1000, agent_state })));
    const stops = body => [...body.matchAll(/<(button|span)([^>]*)>/g)].filter(([, tag, attributes]) =>
      tag === "button" ? !attributes.includes('tabindex="-1"') : attributes.includes("tabindex")).length;
    assert.deepEqual(rowsOf().map(one => stops(one.body)), [2, 1, 1, 1]);
  },

  async the_name_and_look_open_the_window_of_the_agent(){
    for (const [one, address] of [
      [mine("snack"), ["agent", "snack", {}]],
      [row({ in_space: false, listed: true, name: "出題老師" }), ["agent", null, { name: "出題老師" }]],
      [row(), ["agent", null, { agent_id: 88, name: "quiz_teacher" }]],
      [row({ agent_id: null }), ["agent", null, { app_id: 1088, name: "quiz_teacher" }]],
    ]){
      await show([{ ...one, agent_state: "failed" }]);
      press(rowsOf()[0].body, 0); press(rowsOf()[0].body, 1);
      assert.deepEqual(opened(), [address, address]);
    }
  },

  async two_agents_with_one_name_show_their_numbers(){
    await show([row(), row({ agent_id: 89, app_id: 1089 }), row({ agent_id: 90, app_id: 1090, name: "other" })]);
    assert.deepEqual(rowsOf().map(one => one.words), ["quiz_teacher 編號 88 和它聊", "quiz_teacher 編號 89 和它聊", "other 和它聊"]);
    const spoken = () => rowsOf().map(one => buttonsOf(one.body)[1].attributes.match(/aria-label="([^"]*)"/)[1]);
    assert.deepEqual(spoken(), ["和它聊 quiz_teacher 編號 88", "和它聊 quiz_teacher 編號 89", "和它聊 other"]);
    await show([row({ agent_state: "failed" }), row({ agent_id: 89, app_id: 1089, agent_state: null }), row({ agent_id: 90, app_id: 1090, name: "other", agent_state: "failed" })]);
    assert.deepEqual(spoken(), ["查看 quiz_teacher 編號 88", "查看 quiz_teacher 編號 89", "查看 other"]);
  },

  // ---------- 和它聊
  async chat_with_an_agent_of_the_project_and_with_one_of_the_space(){
    await show([mine("snack"), row()]);
    press(rowsOf()[0].body, 1); await settle();
    run("SETTINGS_OPEN = true"); press(rowsOf()[1].body, 1); await settle();
    assert.deepEqual(posted, [["/api/chat/partner", { app_id: 90, name: "我的 snack" }],
                              ["/api/chat/partner", { app_id: 1088, name: "quiz_teacher", in_space: true, agent_id: 88, without_old: false }]]);
  },

  async an_agent_that_is_not_ready_after_all_opens_its_last_step(){
    await show([row()]);
    refuse = { status: 409, data: { code: "not_prepared", error: "還沒準備好" } };
    press(rowsOf()[0].body, 1); await settle();
    assert.deepEqual(opened(), [["connect", null, { agent_id: 88 }]]);
  },

  async an_old_project_is_asked_before_it_goes_on(){
    await show([row()]);
    refuse = { status: 409, data: { code: "old_agent_gone", error: "這個專案原來的 agent 不能用了。" } };
    press(rowsOf()[0].body, 1); await settle();
    assert.match(plain(list()), /原來的 agent 不能用了。 取消 繼續/);
    run("answerTalk(true)"); await settle();
    assert.equal(posted.at(-1)[1].without_old, true);
    assert.doesNotMatch(plain(list()), /繼續/);
  },

  // ---------- the title and the fold
  async the_title_counts_the_agents_and_the_failed_ones_also_when_folded(){
    await show([row(), row({ agent_id: 89, app_id: 1089, agent_state: "failed" }), row({ agent_id: 90, app_id: 1, agent_state: "not_ready" })]);
    assert.equal(title(), "Agent 設定 3 個，1 個失敗");
    assert.match(list(), /id="agents-body" >/);   // open at the first time
    run("toggleFold()");
    assert.equal(title(), "Agent 設定 3 個，1 個失敗");
    assert.match(list(), /id="agents-body" hidden>/);
    assert.equal(kept.foldAgents, "0");
    run("toggleFold()");
    assert.equal(kept.foldAgents, "1");
    await show([row()]);
    assert.equal(title(), "Agent 設定 1 個");
  },

  async a_fold_of_before_counts(){
    await show([row()]);
    assert.match(list(), /aria-expanded="false"/);
  },

  async a_new_agent_is_above_the_list(){
    await show([row()]);
    assert.ok(list().indexOf("＋ 建立 agent") < list().indexOf("data-row"));
    assert.ok(list().indexOf("＋ 建立 agent") < list().indexOf('id="agents-body"'));   // also when the list is folded
  },

  async an_empty_list_has_only_the_title_and_the_button(){
    await show([]);
    assert.equal(title(), "Agent 設定 還沒有");
    assert.match(plain(list()), /＋ 建立 agent/);
    assert.equal(plain(list().split(`id="agent-rows">`)[1]), "");
  },

  // ---------- no answer
  async without_an_answer_no_row_has_a_light(){
    await show(dark([mine("snack"), row()]), { note: "現在讀不到。", no_answer: true });
    assert.equal(title(), "Agent 設定 2 個");
    assert.deepEqual(rowsOf().map(({ body }) => [lamp(body)[0], buttonsOf(body)[1].text]), [["off", "查看"], ["off", "查看"]]);
    assert.equal(plain(list()).split("現在讀不到。").length, 2);   // one sentence
    assert.ok(list().indexOf("現在讀不到。") < list().indexOf('id="agents-body"'));
    run("readAgain()"); await settle();
    assert.equal(asked.at(-1), "/api/project-agents/check?again=1");
  },

  async when_vcstage_itself_gives_no_answer_the_lights_go_out(){
    await show([mine("snack"), row()]);
    answers["/api/project-agents/check"] = { status: 500, data: {} };
    await run("loadProjectAgents()"); await settle();
    assert.deepEqual(rowsOf().map(({ body }) => lamp(body)[0]), ["off", "off"]);
    assert.match(plain(list()), /現在讀不到。/);
    assert.equal(title(), "Agent 設定 2 個");
  },

  async why_some_agents_are_not_there_is_above_the_rows(){
    await show([row()], { limits: ["還有沒讀到的。"] });
    assert.ok(list().indexOf("還有沒讀到的。") < list().indexOf("data-row"));
  },

  // ---------- the health result of the window
  async a_new_health_result_changes_the_light_the_button_and_the_title_together(){
    await show([row(), mine("snack")]);
    const before = buttonsOf(rowsOf()[0].body)[1].attributes.match(/id="([^"]*)"/)[1];
    answers["/api/project-agents/check"] = answer([row({ agent_state: "failed" }), mine("snack")]);
    run(`AGENT_WINDOW = {src: "http://127.0.0.1:9/#do=agent", contentWindow: "the frame"}`);
    const say = data => listeners.message.forEach(each => each({ data, source: "the frame", origin: "http://127.0.0.1:9" }));
    say("agent-window:checked"); await settle();
    assert.deepEqual([...lamp(rowsOf()[0].body), buttonsOf(rowsOf()[0].body)[1].text, title()], ["red", "失敗", "查看", "Agent 設定 2 個，1 個失敗"]);
    answers["/api/project-agents/check"] = answer([row(), mine("snack")]);
    say("agent-window:checked"); await settle();
    const [, button] = buttonsOf(rowsOf()[0].body);
    assert.deepEqual([button.text, button.attributes.match(/id="([^"]*)"/)[1], title()], ["和它聊", before, "Agent 設定 2 個"]);   // the id brings the focus back
    assert.deepEqual(asked.filter(url => url.includes("again")), []);   // the platform gets no question for it
  },

  async the_focus_stays_on_the_button_when_look_becomes_chat(){
    const node = (id, text) => ({ id, textContent: text, dataset: {}, closest: () => li, focus() { page.document.activeElement = this; } });
    const li = { dataset: { row: "file:snack" }, querySelectorAll: () => now, querySelector: () => now[0] };
    let now = [node("who-file:snack", "a"), node("do-file:snack", "查看")];
    page.box = { contains: one => now.includes(one), querySelectorAll: () => [li], closest: () => null };
    page.render = () => { now = [node("who-file:snack", "a"), node("do-file:snack", "和它聊")]; };
    page.document.activeElement = now[1];
    run("keepFocus(box, render)");
    assert.equal(page.document.activeElement, now[1]);
    assert.equal(now[1].textContent, "和它聊");
  },

  async a_row_keeps_its_light_while_the_files_are_read(){
    await show([mine("snack")]);
    answers["/api/project-agents"] = answer(dark([mine("snack", { state: "changed" })]));
    answers["/api/project-agents/check"] = new Promise(() => {});
    const seen = [];
    page.seen = () => seen.push(...rowsOf().map(one => lamp(one.body)[0]));
    run("const draw = renderProjectAgents; renderProjectAgents = () => { draw(); seen(); }; loadProjectAgents();");
    await settle();
    assert.deepEqual([...new Set(seen)], ["good lit"]);
  },

  // ---------- the search
  async nine_agents_have_a_search_by_name_purpose_and_number(){
    await show(many(8));
    assert.ok(!list().includes("agents-find"));
    await show([...many(7), row({ agent_id: 700, app_id: 1, name: "Pirate", purpose: "" }), row({ agent_id: 800, app_id: 2, name: "b", purpose: "講海盜故事" })]);
    assert.ok(list().includes(`placeholder="找名字、用途或編號"`));
    const find = words => { page.words = words; run("SET.find = words; searchAgents()"); return plain(boxes["agent-rows"].innerHTML); };
    assert.equal(find(" pirate "), "Pirate 和它聊");
    assert.equal(boxes["lists-say"].textContent, "找到 1 個");
    assert.equal(find("海盜"), "b 和它聊");
    assert.equal(find("700"), "Pirate 和它聊");
    assert.equal(find("<i>"), "沒有找到「&lt;i&gt;」。");
    run(`SET.find = "700"`);
    await show(many(8));   // no search field any more, so all rows show
    assert.equal(rowsOf().length, 8);
  },

  async a_found_row_opens_its_own_window(){
    await show([...many(9), row({ name: "last" })]);
    run(`SET.find = "last"; searchAgents()`);
    press(boxes["agent-rows"].innerHTML, 0);
    assert.deepEqual(opened(), [["agent", null, { agent_id: 88, name: "last" }]]);
  },

  // ---------- the list goes to a row
  async the_agent_that_the_student_made_comes_into_sight(){
    await show(many(10));
    const scrolled = [];
    page.document.querySelectorAll = selector => selector.includes("data-row") ? rowsOf().map(({ key }) =>
      ({ ...element(), dataset: { row: key }, scrollIntoView: () => scrolled.push(key) })) : [];
    run("toggleFold(); rememberRows(); WORK_DONE = true; SET.find = 'agent_1';");
    await show([...many(10), mine("pirate")]);
    assert.deepEqual(scrolled, ["file:pirate"]);
    assert.match(list(), /aria-expanded="true"/);   // open for now
    assert.equal(kept.foldAgents, "0");             // what the student chose stays
  },

  async the_agent_that_a_page_needs_comes_into_sight(){
    const scrolled = [];
    page.document.querySelectorAll = selector => selector.includes("data-row") ? rowsOf().map(({ key }) =>
      ({ ...element(), dataset: { row: key }, scrollIntoView: () => scrolled.push(key) })) : [];
    const needed = { number: 1, agent: { file: null, name: "海盜店長" } };
    await show([row({ name: "海盜店長" }), row({ name: "海盜店長", in_space: false, state: "not_connected", agent_id: null, app_id: null, agent_state: "not_ready" })], { needed });
    assert.deepEqual(scrolled, ["name:海盜店長"]);
    await show([row()], { needed });
    assert.equal(scrolled.length, 1);   // one time for each hint
  },

  async the_chat_leads_to_the_list(){
    run("PARTNER = {partner: null, agents: []}");
    assert.match(run("otherAgents()"), /onclick="openAgentList\(\)">看全部的 agent…</);
    const jumps = [];
    boxes["fold-agents"] = { ...element("fold-agents"), scrollIntoView: () => jumps.push("list"), focus: () => jumps.push("focus") };
    answers["/api/project-agents"] = answer(dark([row()]));
    answers["/api/project-agents/check"] = answer([row()]);
    run("SETTINGS_OPEN = false; openAgentList()"); await settle(); await settle();
    assert.equal(run("SETTINGS_OPEN"), true);
    assert.deepEqual([...new Set(jumps)], ["list", "focus"]);
  },

  async the_news_for_a_screen_reader_is_one_sentence(){
    await show([row(), mine("snack", { agent_state: "not_ready" })]);
    await show([row(), mine("snack")]);
    assert.equal(boxes["lists-say"].textContent, "我的 snack：正常");
    await show([row({ agent_state: "failed" }), mine("snack", { agent_state: "failed" })]);
    assert.equal(boxes["lists-say"].textContent, "2 個 agent 的狀態改變了");
  },
};

let done = false;
process.on("exit", code => { if (!done && code === 0) process.exitCode = 1; });   // a promise that never settles
tests[process.argv[3]]().then(() => { done = true; }, e => { console.error(e); process.exit(1); });
