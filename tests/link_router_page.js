// 連結 of vans-mcp on the screen, for tests/test_link_router_page.py: node link_router_page.js <shell/static/js> <test>
// The browser and the server are fakes. The server keeps the state of the key, as shell/server.py does.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const settle = () => new Promise(resolve => setTimeout(resolve, 5));
const boxes = {}, asked = [], posted = [], tabs = [];
let popupsBlocked = false, refuse = null;   // refuse: {status, data}, the answer to the next POST
let hold = null;   // a promise that the next POST waits for
const PAGE = "http://router/oauth/authorize?state=1&scope=student+key";
const server = { source: "peas", mock: false, closed: {}, link: { state: "none", closed: "" } };

function answerTo(url){
  const isPeas = server.source === "peas";
  if (url === "/api/status") return {
    mock: server.mock, source: { id: server.source, features: isPeas ? ["agent_list", "router_link"] : ["login", "space", "agent_list", "tool_links"], problem: null, closed: server.closed },
    logged_in: !isPeas, base_url: "", email: "", space_id: isPeas ? "" : "2", app_id: isPeas ? "captain" : "76", agent: "船長", partner: "ok", no_agent: false, list_error: null };
  if (url === "/api/router-link") return { ...server.link };
  if (url === "/api/chat/partner") return { partner: { name: "船長", agent_id: null, app_id: "captain", state: "ok" }, agents: [] };
  if (url === "/api/connection") return { state: "ok" };
  if (url === "/api/spaces") return { spaces: [{ id: 2, name: "班級" }] };
  if (url === "/api/oauth_links") return { mcp: [{ id: 20, name: "vans-mcp", url: "http://platform/connect", connected: false, state: "none" }], api: [] };
  if (url === "/api/sessions") return { sessions: [], current: null };
  if (url.startsWith("/api/project-agents")) return { agents: [], note: null, details: null, limits: [], error: null, no_answer: false, needed: null, request: null,
    window: { url: null, problem: null, made: null }, pages: { unnamed: null, unclear: null, unreadable: [] } };
  return {};
}
async function doPost(url){
  if (hold) await hold;
  if (refuse) return refuse;
  if (url === "/api/router-link/start") return { status: 200, data: { url: PAGE } };
  if (url === "/api/router-link/revoke") server.link.state = "none";
  return { status: 200, data: { ok: true } };
}

const rect = { top: 0, bottom: 0, left: 0, width: 0, height: 0 };
const element = id => ({
  id, innerHTML: "", textContent: "", hidden: false, dataset: {}, style: {}, scrollTop: 0, offsetWidth: 1, offsetHeight: 0, children: [], value: "",
  classList: { add() {}, remove() {}, toggle() {} }, contains: () => false, closest: () => null, querySelector: () => null, querySelectorAll: () => [],
  addEventListener() {}, getBoundingClientRect: () => rect, scrollIntoView() {}, before() {}, replaceChildren() {}, focus() {},
});
const page = {
  console, Date, setTimeout, clearTimeout, setInterval, clearInterval, innerHeight: 900, URL, URLSearchParams, AbortController, TextDecoderStream,
  localStorage: { getItem: () => null, setItem() {} }, sessionStorage: { getItem: () => null, setItem() {}, removeItem() {} },
  addEventListener() {}, ResizeObserver: class { observe() {} },
  open: () => {
    if (popupsBlocked) return null;
    const tab = { url: "", closed: false, opener: page, document: { body: element() }, close() { this.closed = true; } };
    tab.location = { replace: url => { tab.url = url; } };
    tabs.push(tab);
    return tab;
  },
  document: {
    hidden: false, body: element("body"), activeElement: null, getAnimations: () => [], addEventListener() {}, createElement: () => element(),
    querySelectorAll: () => [], getElementById: id => (boxes[id] ??= element(id)),
  },
  fetch: async (url, { method }) => {
    (method === "POST" ? posted : asked).push(url);
    const { status, data } = method === "POST" ? await doPost(url) : { status: 200, data: answerTo(url) };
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
const step = () => boxes["set-3"].innerHTML;
const LIGHT = /<span class="light (\w+)"[^>]*? aria-label="([^"]*)"><i><\/i><\/span>/g;
const words = () => step().replace(LIGHT, " ($1: $2) ").replace(/<[^>]+>/g, " ").replace(/&hellip;/g, "…").replace(/\s+/g, " ").trim();
const open = async state => {
  if (state) server.link.state = state;
  await run("loadStatus()"); await run("openSettings()"); await settle();
};
// A click on the button with this text: it must be there, and not disabled.
const click = async text => {
  const found = [...step().matchAll(/<button([^>]*)>([^<]*)<\/button>/g)].find(([, , said]) => said === text);
  assert.ok(found, `${text}: ${words()}`);
  assert.doesNotMatch(found[1], /\sdisabled/);
  run(found[1].match(/onclick="([^"]+)"/)[1]);
  await settle();
};
const filesChanged = async () => { await run("projectFilesChanged()"); await settle(); };

const tests = {
  async the_student_links_and_sees_the_green_light(){
    await open();
    assert.match(words(), /^3 授權 MCP 工具 MCP 工具 \(gray: 還沒連結\) vans-mcp 連結 .*老師的邀請碼/);
    await click("連結");
    assert.deepEqual(posted, ["/api/router-link/start"]);
    assert.deepEqual([tabs.length, tabs[0].url, tabs[0].opener], [1, PAGE, null]);
    assert.match(words(), /請在新分頁完成/);
    server.link.state = "ok";
    await filesChanged();
    assert.match(words(), /\(good: 能用\) vans-mcp 撤銷$/);
    assert.match(step(), /class="card +ok"/);
  },

  async after_a_closed_tab_the_button_works_again(){
    await open();
    await click("連結");
    assert.match(words(), /沒做完就關掉的話，再按一次「連結」/);
    await click("連結");
    assert.deepEqual([tabs.length, tabs[1].url], [2, PAGE]);
  },

  async a_double_click_opens_one_tab(){
    await open();
    let go;
    hold = new Promise(resolve => { go = resolve; });
    await click("連結");
    assert.match(step(), /<button class="authgo"[^>]* disabled>/);
    run("linkRouter()");
    go();
    await settle();
    assert.deepEqual([tabs.length, posted.length], [1, 1]);
  },

  async a_blocked_tab_becomes_a_link(){
    popupsBlocked = true;
    await open();
    await click("連結");
    assert.ok(step().includes(`href="${PAGE.replace("&", "&amp;")}" target="_blank" rel="noopener"`));
    server.link.state = "ok";
    await filesChanged();
    assert.ok(!step().includes("href="));
  },

  async a_link_that_cannot_start_says_why_as_text(){
    await open();
    refuse = { status: 409, data: { error: "連不到 <b>router</b>。" } };
    await click("連結");
    assert.ok(tabs[0].closed && step().includes("連不到 &lt;b&gt;router&lt;/b&gt;。"));
    refuse = null;
    await click("連結");
    assert.ok(!step().includes("連不到") && tabs[1].url === PAGE);
  },

  async a_key_that_stopped_is_red_and_asks_for_a_new_link(){
    await open("ok");
    server.link.state = "expired";
    await filesChanged();
    assert.match(words(), /\(red: 連結失效\) vans-mcp 連結 .*請重新按「連結」/);
    await click("連結");
    assert.equal(tabs[0].url, PAGE);
  },

  async a_key_that_nobody_could_check_is_gray_with_revoke(){
    await open("unknown");
    assert.match(words(), /\(gray: 無法確認\) vans-mcp 撤銷 現在問不到 router/);
  },

  async revoke_asks_one_time_and_does_not_say_that_the_key_is_dead(){
    await open("ok");
    await click("撤銷");
    assert.deepEqual(posted, []);
    await click("取消");
    await click("撤銷");
    await click("確定撤銷？");
    assert.deepEqual(posted, ["/api/router-link/revoke"]);
    assert.match(words(), /\(gray: 還沒連結\) vans-mcp 連結 .*已刪掉這台電腦上的金鑰。金鑰本身最晚到下課才會停用。/);
    assert.doesNotMatch(words(), /作廢/);
  },

  async a_revoke_that_fails_says_why(){
    await open("ok");
    await click("撤銷");
    refuse = { status: 500, data: { error: "刪不掉這台電腦上的金鑰。" } };
    await click("確定撤銷？");
    assert.match(words(), /\(good: 能用\) vans-mcp 撤銷 刪不掉這台電腦上的金鑰。$/);
  },

  async another_vcstage_has_the_button(){
    server.link.closed = "同一個資料夾已經開著另一個 VCStage。請到先開的那一個按「連結」。";
    await open();
    assert.ok(words().includes(server.link.closed) && !step().includes("<button"));
    await open("ok");
    assert.ok(!words().includes(server.link.closed) && words().endsWith("撤銷"));
  },

  async agent_builder_keeps_its_step_3(){
    server.source = "agent_builder";
    await open();
    assert.match(words(), /^3 授權 MCP 和 API 工具 MCP 工具 \(gray: 還沒連結\) vans-mcp 連結$/);
    assert.ok(step().includes(`href="http://platform/connect"`));
    await filesChanged();
    assert.ok(!asked.includes("/api/router-link"));
  },

  async the_mock_mode_and_a_closed_source_ask_nothing(){
    server.mock = true;
    await open();
    assert.match(words(), /模擬模式不用授權/);
    Object.assign(server, { mock: false, closed: { peas: "還不能用。" } });
    await open();
    assert.match(step(), /class="card locked/);
    assert.ok(!asked.includes("/api/router-link"));
  },
};

let done = false;
process.on("exit", code => { if (!done && code === 0) process.exitCode = 1; });   // a promise that never settles
tests[process.argv[3]]().then(() => { done = true; process.exit(0); }, e => { console.error(e); process.exit(1); });
