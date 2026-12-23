// Step 3 of the 連線設定, for tests/test_auth_page.py: node auth_page.js <shell/static/js> <test>
// The browser and the server are fakes. Each request waits until the test answers it.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const requests = [];   // each fetch: { url, body, answer(data, status) }
const tabs = [];       // each window.open: { url, closed }
const listeners = {};
const animations = [];   // what the browser animates now
let popupsBlocked = false;

const element = () => ({ innerHTML: "", textContent: "", contains: () => false, querySelectorAll: () => [] });
const boxes = {};
const document = {
  hidden: false, activeElement: { tagName: "BODY" }, getAnimations: () => animations,
  getElementById: id => (boxes[id] ??= element()),
  addEventListener: (name, run) => { (listeners[name] ??= []).push(run); },
};
const page = {
  document, console, Date, setTimeout,
  addEventListener: document.addEventListener,
  fetch: (url, { body }) => new Promise(resolve => requests.push({
    url, body: body && JSON.parse(body),
    answer: (data, status = 200) => resolve({ ok: status < 400, status, json: async () => data }),
  })),
  open: () => {
    if (popupsBlocked) return null;
    const tab = { url: "", closed: false, opener: page, document: { body: element() }, close() { this.closed = true; } };
    tab.location = { replace: url => { tab.url = url; } };
    tabs.push(tab);
    return tab;
  },
  // the parts of the other files that step 3 needs
  syncConn() {}, keepPlace: render => render(), findSpaceAgents() {}, goToSpaceAgents() {}, projectAgents: () => "",
  spaceAgents: () => "", spaceChoice: () => "", startLists() {}, loadProjectAgents() {}, onLoginChanged() {},
};
page.window = page;
vm.createContext(page);
for (const file of ["util.js", "lights.js", "settings.js"])
  vm.runInContext(fs.readFileSync(path.join(process.argv[2], file), "utf-8"), page, { filename: file });
const run = code => vm.runInContext(code, page);
run(`STATUS = {logged_in: true, space_id: "2", app_id: "", email: "", base_url: ""}; SETTINGS_OPEN = true; SET.spaces = [];
     wireAuth();`);

const URL_OF = "http://platform/connect?mcp_id=20";
const tool = (state, more = {}) => ({ id: 20, name: "vans-mcp", url: URL_OF, connected: state !== "none", state, ...more });
const list = (...mcp) => ({ mcp, api: [] });
const settle = () => new Promise(resolve => setTimeout(resolve, 5));
const step = () => boxes["set-3"].innerHTML;
const LIGHT = /<span class="light (\w+)"[^>]*? aria-label="([^"]*)"><i><\/i><\/span>/g;
const words = () => step().replace(LIGHT, " ($1: $2) ").replace(/<[^>]+>/g, " ").replace(/\s+/g, " ").trim();
const show = data => { page.given = data; run("SET.auth = given; renderSettings();"); };
const fire = name => (listeners[name] || []).forEach(each => each());
const leave = () => { document.hidden = true; fire("blur"); fire("visibilitychange"); };
const comeBack = () => { document.hidden = false; fire("visibilitychange"); fire("focus"); };
const last = () => requests.at(-1);

const tests = {
  async not_linked_has_only_the_link_button() {
    show(list(tool("none")));
    assert.match(words(), /MCP 工具 \(gray: 還沒連結\) vans-mcp 連結$/);
    assert.ok(step().includes(`href="${URL_OF}"`));
  },

  async linked_is_green_with_a_small_revoke() {
    show(list(tool("ok")));
    assert.match(words(), /MCP 工具 \(good: 能用\) vans-mcp 撤銷$/);
  },

  async a_tool_that_needs_no_authorization_has_nothing_to_revoke() {
    show(list(tool("ok", { connected: false })));
    assert.match(words(), /\(good: 能用\) vans-mcp$/);
  },

  async a_failed_link_is_red_with_the_link_button() {
    show(list(tool("expired")));
    assert.match(words(), /MCP 工具 \(red: 連結失效\) vans-mcp 連結$/);
    assert.match(step(), /<button class="authgo"[^>]*linkAgain/);   // it revokes first
  },

  async a_broken_server_is_red_with_no_button() {
    show(list(tool("broken")));
    assert.match(words(), /MCP 工具 \(red: 無法使用\) vans-mcp 無法使用$/);
    assert.doesNotMatch(step(), /<button|<a /);
  },

  async a_link_that_nobody_could_check_is_gray_with_revoke() {
    show(list(tool("unknown")));
    assert.match(words(), /MCP 工具 \(gray: 無法確認\) vans-mcp 撤銷$/);
  },

  async api_tools_look_the_same() {
    show({ mcp: [], api: [tool("expired")] });
    assert.match(words(), /API 工具 \(red: 連結失效\) vans-mcp 連結$/);
  },

  async the_state_is_not_only_a_color() {
    for (const [state, say] of [["ok", "能用"], ["none", "還沒連結"], ["expired", "連結失效"], ["broken", "無法使用"], ["unknown", "無法確認"]]) {
      show(list(tool(state)));
      assert.match(step(), new RegExp(`class="light \\w+" id="light-mcp-20" role="img" tabindex="0" aria-label="${say}"`));   // the keyboard gets there too
    }
  },

  async the_keyboard_stays_on_the_light_of_its_tool() {
    const node = id => ({ id, textContent: "", closest: () => null, focus() { document.activeElement = this; } });
    const [a, b, c, newB, newC] = ["light-mcp-1", "light-mcp-2", "light-mcp-3", "light-mcp-2", "light-mcp-3"].map(node);
    let now = [a, node(""), b, c];         // the first row has a button, and loses it
    page.box = { contains: one => now.includes(one), querySelectorAll: () => now, closest: () => null };
    page.render = () => { now = [node("light-mcp-1"), newB, newC]; };
    document.activeElement = b;
    run("keepFocus(box, render)");
    assert.equal(document.activeElement, newB);
    page.render = () => { now = [node("light-mcp-1"), newC]; };   // the tool is gone: not the light of another tool
    run("keepFocus(box, render)");
    assert.notEqual(document.activeElement, newC);
  },

  async the_text_of_a_light_goes_away_with_the_step() {
    show(list(tool("ok")));
    boxes.tip.hidden = false;
    run("STATUS = null; renderSettings()");   // the local program stopped
    assert.equal(boxes.tip.hidden, true);
  },

  async a_red_row_says_that_it_revokes() {
    show(list(tool("expired")));
    run(`linkAgain("mcp", 20)`);
    assert.match(words(), /vans-mcp 撤銷中…$/);
  },

  async all_lights_breathe_together_after_a_render() {
    animations.push({ animationName: "glow", startTime: 1234 }, { animationName: "caret-flash", startTime: 99 });
    show(list(tool("ok")));
    assert.deepEqual(animations.map(one => one.startTime), [0, 99]);
  },

  async link_again_revokes_first_and_then_opens_the_link_page() {
    show(list(tool("expired")));
    run(`linkAgain("mcp", 20)`);
    assert.equal(tabs.length, 1);          // in the click itself, or the browser blocks it
    assert.equal(tabs[0].url, "");
    assert.equal(tabs[0].opener, null);
    assert.equal(last().url, "/api/oauth_revoke");
    assert.deepEqual(last().body, { kind: "mcp", id: 20 });
    last().answer({ ok: true });
    await settle();
    assert.equal(tabs[0].url, URL_OF);
    assert.equal(last().url, "/api/oauth_links");
    assert.match(words(), /檢查中… .*\(gray: 還沒連結\) vans-mcp 連結$/);   // before the check: a red row here could revoke the new authorization
    last().answer(list(tool("none")));     // the student closes the link page: not linked, so 連結
    await settle();
    assert.match(words(), /\(gray: 還沒連結\) vans-mcp 連結$/);
  },

  async a_second_click_on_link_again_does_nothing() {
    show(list(tool("expired")));
    run(`linkAgain("mcp", 20); linkAgain("mcp", 20)`);
    assert.equal(tabs.length, 1);
    assert.equal(requests.length, 1);
  },

  async a_failed_revoke_closes_the_page_and_says_why() {
    show(list(tool("expired")));
    run(`linkAgain("mcp", 20)`);
    leave();                               // the new tab hides VCStage
    last().answer({ error: "平台出錯了。" }, 502);
    await settle();
    assert.equal(tabs[0].closed, true);
    assert.equal(tabs[0].url, "");
    comeBack();                            // the check of the way back keeps the reason
    last().answer(list(tool("expired")));
    await settle();
    assert.match(words(), /\(red: 連結失效\) vans-mcp 連結 平台出錯了。$/);
  },

  async a_blocked_page_leaves_the_link_button() {
    popupsBlocked = true;
    show(list(tool("expired")));
    run(`linkAgain("mcp", 20)`);
    last().answer({ ok: true });
    await settle();
    last().answer(list(tool("none")));
    await settle();
    assert.match(words(), /vans-mcp 連結/);
  },

  async the_way_back_checks_again_one_time() {
    show(list(tool("none")));
    leave(); comeBack();
    assert.deepEqual(requests.map(r => r.url), ["/api/oauth_links"]);
    assert.match(words(), /檢查中/);
    last().answer(list(tool("ok")));
    await settle();
    assert.match(words(), /\(good: 能用\) vans-mcp 撤銷$/);
    assert.ok(!words().includes("檢查中"));
  },

  async another_window_counts_as_a_way_back() {
    show(list(tool("none")));
    fire("blur"); fire("focus");
    assert.equal(requests.length, 1);
  },

  async a_click_in_the_stage_is_not_a_way_back() {
    show(list(tool("none")));
    document.activeElement = { tagName: "IFRAME" };
    fire("blur"); fire("focus");
    assert.equal(requests.length, 0);
  },

  async closed_settings_do_not_check() {
    show(list(tool("none")));
    run("SETTINGS_OPEN = false");
    leave(); comeBack();
    assert.equal(requests.length, 0);
  },

  async an_old_answer_does_not_replace_a_new_one() {
    show(list(tool("none")));
    leave(); comeBack();
    leave(); comeBack();
    const [old, now] = requests;
    now.answer(list(tool("ok")));
    await settle();
    old.answer(list(tool("none")));
    await settle();
    assert.match(words(), /\(good: 能用\) vans-mcp/);
  },

  async an_answer_about_the_old_space_does_not_count() {
    show(list(tool("none")));
    leave(); comeBack();
    run("forgetAuth()");                   // another Space or another login
    last().answer(list(tool("ok")));
    await settle();
    assert.equal(run("SET.auth"), null);
    assert.equal(run("SET.authBusy"), false);
  },

  async the_reason_goes_away_when_the_tool_works() {
    show(list(tool("expired")));
    run(`linkAgain("mcp", 20)`);
    last().answer({ error: "平台出錯了。" }, 502);
    await settle();
    last().answer(list(tool("expired")));
    await settle();
    assert.match(words(), /平台出錯了。$/);
    leave(); comeBack();
    last().answer(list(tool("unknown")));  // the check could not run: this does not tell that it works
    await settle();
    assert.match(words(), /平台出錯了。$/);
    leave(); comeBack();                   // they linked it in Agent Builder
    last().answer(list(tool("ok")));
    await settle();
    assert.match(words(), /\(good: 能用\) vans-mcp 撤銷$/);
  },

  async the_reason_stays_until_the_tool_is_revoked() {
    for (const before of ["unknown", "ok"]) {
      show(list(tool(before)));
      run(`doRevoke("mcp", 20)`);
      last().answer({ error: "平台出錯了。" }, 502);
      await settle();
      last().answer(list(tool(before === "ok" ? "expired" : "ok")));   // the record is still there
      await settle();
      assert.match(words(), /平台出錯了。$/);
      leave(); comeBack();                 // they revoked it in Agent Builder
      last().answer(list(tool("none")));
      await settle();
      assert.match(words(), /\(gray: 還沒連結\) vans-mcp 連結$/);
    }
  },

  async the_reason_stays_when_the_server_of_the_tool_does_not_answer() {
    show(list(tool("expired")));
    run(`linkAgain("mcp", 20)`);
    last().answer({ error: "平台出錯了。" }, 502);
    await settle();
    last().answer(list(tool("broken")));   // nobody knows if the authorization works
    await settle();
    assert.match(words(), /平台出錯了。$/);
  },

  async the_reason_stays_when_the_tool_still_fails_without_a_record() {
    const failed = { ...tool("expired"), connected: false };
    show(list(failed));
    run(`linkAgain("mcp", 20)`);
    last().answer({ error: "平台出錯了。" }, 502);
    await settle();
    last().answer(list(failed));
    await settle();
    assert.match(words(), /平台出錯了。$/);
  },

  async the_reason_goes_away_when_the_record_is_gone() {
    show(list(tool("ok")));
    run(`doRevoke("mcp", 20)`);
    last().answer({ error: "平台出錯了。" }, 502);
    await settle();
    last().answer(list({ ...tool("broken"), connected: false }));
    await settle();
    assert.doesNotMatch(words(), /平台出錯了/);
  },

  async a_late_revoke_answer_does_not_count_in_a_new_space() {
    show(list(tool("expired")));
    run(`linkAgain("mcp", 20)`);
    run("forgetAuth()");
    show(list(tool("none")));
    requests[0].answer({ error: "平台出錯了。" }, 502);
    await settle();
    assert.equal(tabs[0].closed, true);
    assert.equal(requests.length, 1);
    assert.match(words(), /\(gray: 還沒連結\) vans-mcp 連結$/);
  },

  async no_check_starts_while_a_revoke_runs() {
    show(list(tool("expired")));
    run(`linkAgain("mcp", 20)`);
    run("loadAuth()");                     // the student opens the settings again
    run(`linkAgain("mcp", 20)`);
    assert.equal(requests.length, 1);
    assert.equal(tabs.length, 1);
  },

  async link_again_waits_for_the_check() {
    show(list(tool("expired")));
    leave(); comeBack();                   // they linked it somewhere else: a click now would revoke that
    assert.match(step(), /disabled>連結/);
    last().answer(list(tool("expired")));
    await settle();
    assert.doesNotMatch(step(), /disabled/);
  },

  async a_way_back_while_it_revokes_waits_for_the_revoke() {
    show(list(tool("expired")));
    run(`linkAgain("mcp", 20)`);
    leave(); comeBack();
    assert.equal(requests.length, 1);
    last().answer({ ok: true });
    await settle();
    assert.equal(last().url, "/api/oauth_links");
  },

  async there_is_no_check_again_button() {
    show(list(tool("ok")));
    assert.ok(!step().includes("重新檢查"));
  },
};

let done = false;
process.on("exit", code => { if (!done && code === 0) process.exitCode = 1; });   // a promise that never settles
tests[process.argv[3]]().then(() => { done = true; }, e => { console.error(e); process.exit(1); });
