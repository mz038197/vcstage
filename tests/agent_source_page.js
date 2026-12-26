// The agent 來源 on the screen, for tests/test_agent_source_page.py: node agent_source_page.js <shell/static/js> <test>
// The browser and the server are fakes. The server keeps the source, as shell/server.py does.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const settle = () => new Promise(resolve => setTimeout(resolve, 5));
const boxes = {}, asked = [], posted = [], kept = {};
let refuse = null;   // the answer to the next choice: {status, data}
const server = { source: "agent_builder", problem: null, closed: {}, install: null, loggedIn: true, peasWorks: true, link: null, connection: "ok" };

const ALL = ["login", "space", "agent_list", "tool_links"];
const PEOPLE = {
  agent_builder: { partner: { name: "海盜店長", agent_id: 3, app_id: 76, state: "ok" }, agents: [{ name: "海盜店長", agent_id: 3, app_id: 76, why: null }] },
  peas: { partner: { name: "船長", agent_id: null, app_id: "captain", state: "ok" },
          agents: [{ name: "船長", agent_id: null, app_id: "captain", why: null }, { name: "<b>廚師</b>", agent_id: null, app_id: "cook", why: null },
                   { name: "壞的", agent_id: null, app_id: "bad", why: "bad.md：還沒有寫名字。" }] },
};
const FILES = [["船長", "captain", ""], ["<b>廚師</b>", "cook", ""], ["bad", "bad", "bad.md：還沒有寫名字。"]].map(([name, file, text]) => ({
  file, name, purpose: "", agent_id: null, app_id: file, state: text ? "broken" : "latest", agent_state: text ? "failed" : "ok", label: "", text,
  notes: [], can_chat: !text, in_space: false, place: null, pages: [], unnamed_pages: [], maybe_pages: [], unloaded_files: [], rename: null, buttons: [] }));
function answerTo(url){
  const isPeas = server.source === "peas";
  if (url === "/api/status") return {
    mock: true, source: { id: server.source, features: isPeas ? ["agent_list"] : ALL, problem: server.problem, closed: server.closed, install: server.install },
    ...(isPeas ? { logged_in: false, base_url: "", email: "", space_id: "", app_id: server.peasWorks ? "captain" : "", agent: server.peasWorks ? "船長" : "", link: server.link }
      : { logged_in: server.loggedIn, base_url: "http://p", email: "a@b.c", space_id: "2", app_id: "76", agent: "海盜店長" }),
    partner: "ok", no_agent: false, list_error: isPeas && !server.peasWorks ? "還不能用 PEAS。" : null };
  if (url === "/api/chat/partner") return PEOPLE[server.source];
  if (url === "/api/connection") return { state: server.connection };
  if (url === "/api/spaces") return { spaces: [{ id: 2, name: "班級" }] };
  if (url === "/api/oauth_links") return { mcp: [], api: [] };
  if (url === "/api/sessions") return { sessions: server.noChats ? [] : [{ id: `s-${server.source}`, name: `${server.source} 的對話`, updated: 1 }], current: null };
  if (url.startsWith("/api/project-agents")) return { agents: isPeas ? FILES : [], note: null, details: null, limits: [], error: null, no_answer: false, needed: null, request: null,
    window: { url: "http://127.0.0.1:9/", problem: null, made: null }, pages: { unnamed: null, unclear: null, unreadable: [] } };
  return {};
}
function doPost(url, body){
  if (url === "/api/agent-source"){
    if (refuse) return refuse;
    if (body.source === "peas" && server.install && server.install.state !== "ready"){   // as shell/server.py does
      server.install = { state: "running", text: "正在下載和安裝套件：lxml（已經 3 秒）" };
      return { status: 200, data: { ok: true, installing: true } };
    }
    Object.assign(server, { source: body.source, problem: null });
  }
  if (url === "/api/session/open") return { status: 200, data: { messages: [{ role: "user", text: `在 ${body.session_id}` }] } };
  return { status: 200, data: { ok: true } };
}

const rect = { top: 0, bottom: 0, left: 0, width: 0, height: 0 };
const element = id => ({
  id, innerHTML: "", textContent: "", hidden: false, dataset: {}, style: {}, scrollTop: 0, offsetWidth: 1, offsetHeight: 0, children: [], value: "",
  classList: { add() {}, remove() {}, toggle() {} }, contains: () => false, closest: () => null, querySelector: () => null, querySelectorAll: () => [],
  addEventListener() {}, getBoundingClientRect: () => rect, scrollIntoView() {}, before() {}, replaceChildren() {}, focus() {},
});
const installButton = { disabled: false };
const radios = ["agent_builder", "peas"].map(value => ({ value, disabled: false })), wait = { hidden: true };
const page = {
  console, Date, setTimeout, clearTimeout, setInterval, clearInterval, innerHeight: 900, URL, URLSearchParams, AbortController, TextDecoderStream,
  localStorage: { getItem: key => kept[key] ?? null, setItem: (key, value) => { kept[key] = value; } },
  sessionStorage: { getItem: () => null, setItem() {}, removeItem() {} },
  addEventListener() {}, ResizeObserver: class { observe() {} },
  document: {
    hidden: false, body: element("body"), activeElement: null, getAnimations: () => [], addEventListener() {}, createElement: () => element(),
    querySelectorAll: what => what.includes("agent-source") ? radios : what === "#source-wait" ? [wait] : what === "#b-peas-install" ? [installButton] : [],
    getElementById: id => (boxes[id] ??= element(id)),
  },
  fetch: async (url, { method, body }) => {
    if (method !== "POST") asked.push(url); else posted.push([url, JSON.parse(body)]);
    const { status, data } = method === "POST" ? doPost(url, JSON.parse(body)) : { status: 200, data: answerTo(url) };
    return { ok: status < 400, status, json: async () => data };
  },
};
page.window = page;
page.document.activeElement = page.document.body;
vm.createContext(page);
const html = fs.readFileSync(path.join(process.argv[2], "..", "index.html"), "utf-8");
for (const [, file] of html.matchAll(/<script src="\/static\/([^"]+)"/g)){   // in the order of the page
  let text = fs.readFileSync(path.join(process.argv[2], "..", file), "utf-8");
  if (file.endsWith("main.js")) text = text.replace(/^boot\(\);$/m, "");
  vm.runInContext(text, page, { filename: file });
}
const run = code => vm.runInContext(code, page);
const plain = html => html.replace(/<[^>]+>/g, " ").replace(/&hellip;/g, "…").replace(/\s+/g, " ").trim();
const step = n => boxes[`set-${n}`].innerHTML;
const words = n => plain(step(n));
const open = async () => { await run("loadStatus()"); run("loadSessions(true)"); await run("openSettings()"); await settle(); };
const choose = async id => { await run(`chooseSource("${id}")`); await settle(); };
const radio = id => step(1).match(new RegExp(`<input type="radio"[^>]*id="source-${id}"[^>]*>`, "s"))[0];
const isOn = id => /\schecked/.test(radio(id));
const isOff = id => /\sdisabled/.test(radio(id));
const chat = () => run("CHAT.map(m => m.text).join()");

const tests = {
  async step_1_has_two_choices_that_say_the_difference(){
    await open();
    assert.ok(isOn("agent_builder") && !isOn("peas") && !isOff("peas"));
    for (const said of ["Agent Builder 要登入，可以和隊友共用", "PEAS 用邀請碼，在這台電腦執行。老師可能看得到對話和檔案內容"])
      assert.ok(words(1).includes(said), said);
    assert.match(step(1), /<legend class="sr-only">agent 在哪裡執行<\/legend>/);   // only for a screen reader
  },

  async agent_builder_keeps_its_steps(){
    await open();
    assert.match(words(1), /^1 登入 Agent Builder .*已登入： a@b\.c （http:\/\/p） 用別的帳號登入$/);
    assert.match(words(2), /^2 選擇 Space 和 agent .*Agent 設定.*＋ 建立 agent/);
    assert.match(words(3), /^3 授權 MCP 和 API 工具/);
    assert.match(words(4), /^4 測試 送出測試訊息$/);
    server.loggedIn = false;
    await run("refreshSettings()");
    assert.ok(step(1).includes(`id="f-pass"`) && isOn("agent_builder"));
  },

  async an_empty_chat_has_only_the_name_of_the_agent(){
    server.noChats = true;
    await open();
    assert.equal(boxes.messages.innerHTML, `<div class="empty">和「海盜店長」聊聊看</div>`);
    await choose("peas");
    assert.equal(boxes.messages.innerHTML, `<div class="empty">和「船長」聊聊看</div>`);
  },

  async peas_hides_the_parts_of_agent_builder(){
    await open();
    await choose("peas");
    assert.deepEqual(posted.find(([url]) => url === "/api/agent-source")[1], { source: "peas", confirmed: false });
    assert.ok(isOn("peas") && !isOn("agent_builder"));
    const all = [1, 2, 3, 4].map(step).join("");
    for (const gone of ["f-pass", "f-email", "f-base", "f-space", "doLogout", "linkAgain"])
      assert.ok(!all.includes(gone), gone);
    assert.equal(boxes["dock-title"].textContent, "連線設定");
    run("closeSettings()");
    assert.equal(boxes["dock-title"].textContent, "PEAS agent");
    assert.equal(run("connState()"), "ok");
  },

  async peas_asks_nothing_of_agent_builder(){
    server.source = "peas";
    await open();
    for (const url of ["/api/spaces", "/api/oauth_links", "/api/project-agents/check?opened=1"]) assert.ok(!asked.includes(url), url);
    assert.match(words(4), /^4 測試 送出測試訊息$/);
    assert.doesNotMatch(step(4), /class="card locked/);
  },

  async step_2_of_peas_is_the_same_list(){
    server.source = "peas";
    await open();
    assert.match(words(2), /^2 選擇 agent /);
    const list = boxes["project-agents"].innerHTML;   // it has its own box
    assert.match(plain(list), /^Agent 設定 3 個，1 個失敗 ＋ 建立 agent /);
    assert.doesNotMatch(words(2) + list, /Space|還沒登入|送出/);
    assert.doesNotMatch(list.match(/<button[^>]*id="make-agent"[^>]*>/s)[0], /disabled/);
    const rows = list.split("<li ").slice(1);
    assert.deepEqual(rows.map(row => /和它聊/.test(row)), [true, true, false]);
    assert.ok(rows[1].includes("&lt;b&gt;廚師") && !rows[1].includes("<b>廚師"));
    await run("talkToAgent(SET.project[1])");
    assert.deepEqual(posted.find(([url]) => url === "/api/chat/partner")[1], { app_id: "cook", name: "<b>廚師</b>" });
  },

  async the_message_names_the_agent_on_the_screen(){
    server.source = "peas";
    await open();
    assert.equal(run("chatAppId()"), "captain");
    await choose("agent_builder");
    assert.equal(run("chatAppId()"), 76);
  },

  async the_chats_follow_the_source(){
    await open();
    assert.equal(chat(), "在 s-agent_builder");
    await choose("peas");
    assert.equal(chat(), "在 s-peas");
    await choose("agent_builder");
    assert.equal(chat(), "在 s-agent_builder");
    assert.match(words(2), /班級/);   // the Space is there again
  },

  async the_light_of_a_peas_agent_follows_its_file(){
    server.source = "peas";
    await open();
    const [captain] = FILES;
    FILES[0] = { ...captain, state: "broken", agent_state: "failed", text: "captain.md：壞了。" };
    await run("projectFilesChanged()");
    await settle();
    assert.equal(run("SET.project[0].agent_state"), "failed");
    FILES[0] = captain;
    await run("projectFilesChanged()");
    await settle();
    assert.equal(run("SET.project[0].agent_state"), "ok");
  },

  async the_question_lists_the_agents_and_their_pages(){
    await open();
    refuse = { status: 409, data: { code: "agents_stay", error: "下面的 agent 不能用。",
      agents: [{ name: "<i>店長</i>", pages: ["商店", "<i>頁</i>"], why: null }, { name: "cook", pages: [], why: "cook.md：壞了。" }] } };
    await choose("peas");
    assert.ok(isOn("agent_builder"));
    for (const said of ["下面的 agent 不能用。", "&lt;i&gt;店長&lt;/i&gt; 用在：商店、&lt;i&gt;頁&lt;/i&gt;", "cook cook.md：壞了。 沒有找到用它的網頁", "取消", "換過去"])
      assert.ok(words(1).includes(said), said);
    run("answerSource(false)");
    assert.ok(!words(1).includes("換過去") && isOn("agent_builder"));
    assert.equal(posted.filter(([url]) => url === "/api/agent-source").length, 1);

    await choose("peas");
    refuse = null;
    await run("answerSource(true)");
    await settle();
    assert.deepEqual(posted.filter(([url]) => url === "/api/agent-source").at(-1)[1], { source: "peas", confirmed: true });
    assert.ok(isOn("peas") && !words(1).includes("換過去"));
  },

  async a_choice_that_came_with_git_shows_too(){
    await open();
    server.source = "peas";
    await run("projectFilesChanged()");
    await settle();
    assert.ok(isOn("peas"));
    assert.equal(chat(), "在 s-peas");
  },

  async nobody_can_choose_during_a_reply(){
    await open();
    run("SENDING = true; syncSessions()");
    assert.ok(radios.every(one => one.disabled) && !wait.hidden);
    run("renderSettings()");
    assert.ok(isOff("agent_builder") && isOff("peas"));
    run("SENDING = false; syncSessions()");
    assert.ok(radios.every(one => !one.disabled) && wait.hidden);
  },

  async a_refused_choice_says_why_and_the_old_one_stays(){
    await open();
    refuse = { status: 409, data: { error: "它正在回答。請等一下再換。", code: "chat_running" } };
    await choose("peas");
    assert.ok(isOn("agent_builder") && words(1).includes("它正在回答。請等一下再換。"));
    refuse = null;
    await choose("peas");
    assert.ok(isOn("peas") && !words(1).includes("它正在回答。請等一下再換。"));
  },

  async a_closed_source_says_why(){
    server.closed = { peas: "還不能用 PEAS。" };
    await open();
    assert.ok(isOff("peas") && !isOff("agent_builder") && words(1).includes("還不能用 PEAS。"));
  },

  async a_closed_source_from_git_leaves_the_way_back(){
    Object.assign(server, { source: "peas", closed: { peas: "還不能用 PEAS。" }, peasWorks: false });
    await open();
    assert.ok(!isOff("agent_builder"));
    for (const n of [2, 3, 4]) assert.match(step(n), /class="card locked/);
    assert.equal(run("connState()"), "setup");
    assert.match(boxes.messages.innerHTML, /還不能用 PEAS。/);
    await choose("agent_builder");
    assert.match(words(1), /登入 Agent Builder/);
  },

  async the_first_choice_of_peas_shows_the_installation(){
    server.install = { state: "needed", text: "還沒有安裝。" };
    await open();
    assert.ok(words(1).includes("第一次選 PEAS 時要下載套件。需要網路") && !isOff("peas") && !step(1).includes("b-peas-install"));
    await choose("peas");
    assert.ok(isOn("agent_builder") && isOff("peas") && !isOff("agent_builder"));
    assert.match(words(1), /正在下載和安裝套件：lxml（已經 3 秒）。裝好後會換成 PEAS/);
    const before = step(1);
    server.install = { state: "running", text: "正在檢查 PEAS（已經 9 秒）" };
    await run("loadStatus()");
    assert.match(boxes["peas-install"].textContent, /^正在檢查 PEAS（已經 9 秒）/);
    assert.equal(step(1), before);   // what the student types in step 1 stays
    Object.assign(server, { source: "peas", install: { state: "ready", text: null } });
    await new Promise(resolve => setTimeout(resolve, 1200));   // the screen asks by itself
    assert.ok(isOn("peas") && !step(1).includes("peas-install"));
    assert.equal(chat(), "在 s-peas");
  },

  async a_failed_installation_says_why_and_has_a_button(){
    server.install = { state: "running", text: "正在準備 Python" };
    await open();
    server.install = { state: "failed", text: "下載時<b>網路</b>斷了。" };
    await run("loadStatus()");
    assert.ok(isOn("agent_builder") && !isOff("peas") && step(1).includes("下載時&lt;b&gt;網路"));
    assert.match(step(1), /id="b-peas-install"\s+onclick="chooseSource\('peas'\)" >再試一次</);
    run("SENDING = true; syncSessions()");
    assert.ok(installButton.disabled);
    run("SENDING = false; syncSessions()");
    assert.ok(!installButton.disabled);
    await choose("peas");
    assert.match(words(1), /正在下載/);
  },

  async a_peas_project_from_git_asks_for_the_installation(){
    Object.assign(server, { source: "peas", peasWorks: false, install: { state: "needed", text: "這台電腦還沒有安裝 PEAS。" } });
    await open();
    assert.ok(isOn("peas") && !isOff("agent_builder"));
    assert.match(words(1), /這台電腦還沒有安裝 PEAS。 安裝 PEAS$/);
    for (const n of [2, 3, 4]) assert.match(step(n), /class="card locked/);
    assert.doesNotMatch(words(2) + words(3), /先完成/);   // gray is enough
    Object.assign(server, { peasWorks: true, install: { state: "ready", text: null } });
    await run("loadStatus()");
    await settle();
    assert.doesNotMatch(step(2), /class="card locked/);
  },

  async without_a_link_the_chat_names_step_3_and_step_4_is_only_gray(){
    Object.assign(server, { source: "peas", link: "none", connection: "unlinked", noChats: true });
    await open();
    assert.equal(run("connState()"), "unlinked");
    assert.doesNotMatch(step(3), /我的工具/);   // it connects by itself (docs/adr/0014)
    assert.equal(boxes["conn-text"].textContent, "還沒連結");
    assert.match(boxes.messages.innerHTML, /還沒連結 vans-mcp.*在第 3 步按「連結」.*打開連線設定/);
    assert.equal(words(4), "4 測試 送出測試訊息");
    assert.match(step(4), /class="card locked/);
    server.link = "expired";
    await run("loadStatus()");
    assert.equal(boxes["conn-text"].textContent, "要重新連結");
    Object.assign(server, { link: "ok", connection: "ok" });   // agents-change comes after 連結
    await run("projectFilesChanged()");
    await settle();
    assert.equal(boxes["conn-text"].textContent, "已連線");
    assert.doesNotMatch(boxes.messages.innerHTML, /連結/);
    assert.doesNotMatch(step(4), /class="card locked/);
  },

  async a_key_that_the_router_refuses_shows_at_the_next_check(){
    Object.assign(server, { source: "peas", link: "ok" });
    await open();
    Object.assign(server, { link: "expired", connection: "unlinked" });
    await run("checkPlatform(true)");
    await settle();
    assert.equal(run("connState()"), "unlinked");
  },

  async peas_does_not_speak_of_the_server_of_the_school(){
    Object.assign(server, { source: "peas", link: "ok", connection: "unknown" });
    await open();
    assert.equal(boxes["conn-text"].textContent, "無法確認 router");
    assert.equal(run(`errorHint("network")`), "");
    await choose("agent_builder");
    assert.match(run(`errorHint("network")`), /學校的伺服器/);
    assert.equal(boxes["conn-text"].textContent, "無法確認 agent");
  },

  // peas_tools.py: the agent cannot use a group of tools, and the reply goes on.
  async a_notice_stays_over_the_answer(){
    Object.assign(server, { source: "peas", link: "ok" });
    await open();
    run(`streamChat = async (_body, hear) => { hear({notice: "接不上「<b>我的工具</b>」。"}); hear({activity: "tool", tool: "use_my_tool", text: "正在使用：登記點心"}); during = renderChatLog();
      hear({delta: "我還在"}); hear({done: true}); }; during = "";`);
    boxes.dmsg.value = "你好";
    await run("sendChat()");
    assert.match(run("during"), /接不上「&lt;b&gt;我的工具&lt;\/b&gt;」.*正在使用：登記點心/s);
    assert.match(boxes.messages.innerHTML, /class="note"[^>]*>接不上「&lt;b&gt;.*我還在/s);
  },

  async a_notice_about_the_agreement_opens_the_window_of_the_agent(){
    Object.assign(server, { source: "peas", link: "ok" });
    await open();
    run(`openAgentWindow = (...given) => { opened = given; }; opened = null;
      streamChat = async (_body, hear) => { hear({notice: "別的。"}); hear({notice: "還沒有同意。", agent_window: "captain"}); hear({delta: "好"}); hear({done: true}); };`);
    boxes.dmsg.value = "你好";
    await run("sendChat()");
    const html = boxes.messages.innerHTML, [press, ...more] = [...html.matchAll(/<button[^>]*onclick="(openAgentWindow[^"]*)"[^>]*>看警告</g)];
    assert.ok(press && !more.length && html.indexOf("別的。") < html.indexOf("還沒有同意。"));
    run(press[1]);
    assert.deepEqual([...run("opened")], ["agent", "captain"]);
  },

  async a_notice_can_have_an_address_to_open(){
    Object.assign(server, { source: "peas", link: "ok" });
    await open();
    run(`streamChat = async (_body, hear) => { hear({notice: "請連結 Google。", link: "https://mcp.example/connect?a=1&b=\\"x"}); hear({delta: "好"}); hear({done: true}); }`);
    boxes.dmsg.value = "你好";
    await run("sendChat()");
    assert.match(boxes.messages.innerHTML, /請連結 Google。.*<a href="https:\/\/mcp\.example\/connect\?a=1&amp;b=&quot;x" target="_blank" rel="noopener noreferrer">/s);
  },

  async a_broken_choice_has_a_note_and_no_mark(){
    server.problem = "看不懂 agent-source.json。";
    await open();
    assert.ok(!isOn("agent_builder") && !isOn("peas") && words(1).includes("看不懂 agent-source.json。"));
    await choose("agent_builder");
    assert.ok(isOn("agent_builder"));
  },
};

let done = false;
process.on("exit", code => { if (!done && code === 0) process.exitCode = 1; });   // a promise that never settles
tests[process.argv[3]]().then(() => { done = true; process.exit(0); }, e => { console.error(e); process.exit(1); });
