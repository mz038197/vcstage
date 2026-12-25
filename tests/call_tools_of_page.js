// The functions of the page in a 即時通話, for tests/test_ai_call_tools_of_page.py: node call_tools_of_page.js <ai.js> <test>
// The page and its fakes are in captions_page.js. The test is VCStage: it asks for a run and looks at the result.
const assert = require("node:assert/strict");
const { ai, asked, everythingIsOff, isOpen, plain, run, settle, sockets, until } = require("./captions_page.js");
const { SHOPKEEPER, start, STOPPED } = require("./call_page.js");

const VALUES = [{ name: "kind", label: "種類", type: "text" }, { name: "most", type: "integer", required: false }];
const MENU = { name: "show_menu", title: "顯示菜單", purpose: "在畫面上顯示菜單。", values: VALUES };

/** A call with one function of the page. */
const startWith = (run, options = {}) => start({ instructions: SHOPKEEPER, tools: [{ ...MENU, run }], ...options });
const asks = (socket, values = { kind: "熱的" }, id = "run_1") => socket.says({ type: "run_tool", id, name: "show_menu", values });
const results = (socket) => socket.messages.filter(({ type }) => type === "tool_result");
/** The answer of the page when its function is this one. */
async function answerOf(run) {
  const { call, socket } = await startWith(run);
  asks(socket);
  await until(() => results(socket).length);
  assert.ok(await isOpen(call.finished));   // the call goes on
  assert.equal(results(socket).length, 1);
  const { type, id, ...answer } = results(socket)[0];
  assert.equal(id, "run_1");
  return answer;
}

const tests = {
  async the_shell_gets_the_definition_without_the_function() {
    const { socket } = await start({ instructions: SHOPKEEPER, tools: ["order_snack", { ...MENU, run() {} }] });
    assert.deepEqual(socket.messages, [{ type: "start", instructions: SHOPKEEPER, tools: ["order_snack", MENU] }]);
  },

  async the_function_gets_the_values_and_the_shell_gets_the_result() {
    const got = [];
    const answer = await answerOf((...given) => { got.push(plain(given)); return "有 3 種"; });
    assert.deepEqual(got, [[{ kind: "熱的" }]]);
    assert.deepEqual(answer, { ok: true, result: "有 3 種" });
  },

  async an_async_function_works() {
    let ready;
    const { socket } = await startWith(() => new Promise((resolve) => { ready = resolve; }));
    asks(socket);
    await settle();
    assert.deepEqual(results(socket), []);
    ready("好了");
    await until(() => results(socket).length);
    assert.deepEqual(results(socket), [{ type: "tool_result", id: "run_1", ok: true, result: "好了" }]);
  },

  async without_a_return_value_it_is_done() {
    assert.deepEqual(await answerOf(() => {}), { ok: true });
  },

  async null_is_no_return_value() {
    assert.deepEqual(await answerOf(async () => null), { ok: true });
  },

  async a_result_that_is_no_text_goes_as_json() {
    assert.deepEqual(await answerOf(() => [{ 點心: "布丁", count: 2 }]), { ok: true, result: '[{"點心":"布丁","count":2}]' });
  },

  async zero_and_false_are_results() {
    assert.deepEqual(await answerOf(() => 0), { ok: true, result: "0" });
  },

  async a_very_long_result_is_cut_before_it_goes_out() {
    const { ok, result } = await answerOf(() => "長".repeat(20_000_000));
    assert.ok(ok && result.length > 2000 && result.length <= 100_000);   // the shell cuts it for the AI
  },

  async a_function_that_throws_gives_the_reason() {
    assert.deepEqual(await answerOf(() => { throw new TypeError("沒有這個菜單"); }), { ok: false, message: "TypeError: 沒有這個菜單" });
  },

  async an_async_function_that_fails_gives_the_reason() {
    assert.deepEqual(await answerOf(async () => { throw new Error("壞了"); }), { ok: false, message: "Error: 壞了" });
  },

  async anything_can_be_thrown() {
    const { ok, message } = await answerOf(() => { throw Object.create(null); });   // String() of it throws
    assert.ok(ok === false && message);
  },

  async a_result_that_json_cannot_hold_is_a_failure() {
    const circle = {};
    circle.self = circle;
    for (const result of [circle, 5n, () => {}, Symbol("x")]) {
      const { socket } = await startWith(() => result);
      asks(socket);
      await until(() => results(socket).length);
      const [{ ok, message }] = results(socket);
      assert.equal(ok, false);
      assert.ok(message.includes("回傳") && message.includes("文字"), message);
      ai.stopCall();
      await until(() => socket.messages.at(-1).type === "stop");
      socket.says({ type: "ended", ...STOPPED });
      await settle();
    }
  },

  async on_tool_gets_what_the_shell_says_of_the_function() {
    const told = [];
    const { socket } = await startWith(() => { told.push("runs"); throw new Error("壞了"); }, { onTool: (tool) => told.push(plain(tool)) });
    const tool = { name: "show_menu", title: "顯示菜單" };
    socket.says({ type: "tool", ...tool, state: "started" });
    asks(socket);
    await until(() => results(socket).length);
    socket.says({ type: "tool", ...tool, state: "failed", message: "執行時出錯：Error: 壞了" });
    assert.deepEqual(told, [{ ...tool, state: "started" }, "runs", { ...tool, state: "failed", message: "執行時出錯：Error: 壞了" }]);
  },

  async a_definition_without_a_function_is_an_error_before_anything_opens() {
    for (const tool of [MENU, { ...MENU, run: "show" }, { ...MENU, run: undefined, execute() {} }]) {
      const error = await ai.call({ instructions: SHOPKEEPER, tools: [tool] }).then(() => assert.fail("it started"), (e) => e);
      assert.equal(error.code, "wrong_tools");
      assert.ok(error.message.includes("show_menu") && error.message.includes("run"), error.message);
    }
    assert.deepEqual([asked.length, sockets.length], [0, 0]);
    await startWith(() => {});   // the user can call again
  },

  async a_definition_that_json_cannot_hold_is_an_error() {
    const values = [];
    values.push({ name: "kind", type: "text", label: values });
    await assert.rejects(ai.call({ instructions: SHOPKEEPER, tools: [{ ...MENU, values, run() {} }] }), { code: "wrong_tools" });
    assert.deepEqual([asked.length, sockets.length], [0, 0]);
  },

  async what_is_no_definition_goes_to_the_shell() {   // it has the text for it
    const { socket } = await start({ instructions: SHOPKEEPER, tools: [null, 5, ["order_snack"]] });
    assert.deepEqual(socket.messages[0].tools, [null, 5, ["order_snack"]]);
  },

  async after_the_user_hangs_up_no_function_starts() {
    let runs = 0;
    const { call, socket } = await startWith(() => { runs += 1; });
    call.stop();
    asks(socket);   // it was on its way
    await until(() => socket.messages.at(-1).type === "stop");
    asks(socket, {}, "run_2");
    socket.says({ type: "ended", ...STOPPED });
    asks(socket, {}, "run_3");
    await call.finished;
    await settle();
    assert.equal(runs, 0);
    everythingIsOff();
  },

  async a_result_after_the_end_is_not_sent() {
    let ready;
    const { call, socket } = await startWith(() => new Promise((resolve) => { ready = resolve; }));
    asks(socket);
    socket.says({ type: "ended", code: "class_ended", message: "下課了。" });
    assert.equal((await call.finished).code, "class_ended");
    ready("太晚了");
    await settle();
    assert.deepEqual(results(socket), []);
  },

  async the_user_can_hang_up_while_a_function_runs() {
    const { call, socket } = await startWith(() => new Promise(() => {}));
    asks(socket);
    socket.says({ type: "words", turns: [] });
    assert.ok(await isOpen(call.finished));
    call.stop();   // the button works
    await until(() => socket.messages.at(-1).type === "stop");
    everythingIsOff();
  },
};

run(tests);
