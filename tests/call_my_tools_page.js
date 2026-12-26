// The 我的工具 of 即時通話 in stage/ai.js, for tests/test_ai_call_page_my_tools.py: node call_my_tools_page.js <ai.js> <test>
// The page and its fakes are in captions_page.js. The sound of the AI is in call_page.js.
const assert = require("node:assert/strict");
const { ai, asked, everythingIsOff, isOpen, run, sockets, until } = require("./captions_page.js");
const { SHOPKEEPER, start, STOPPED } = require("./call_page.js");

const TOOL = { name: "order_snack", title: "登記點心" };
const REASON = "工具「登記點心（order_snack）」執行時出錯。tools/order_snack.py 第 6 行：ValueError: 沒有了\n它可能已經做了一部分。";

/** A call with 登記點心, and all that onTool got. */
async function startWithTool(options = {}) {
  const told = [];
  const { call, socket } = await start({ instructions: SHOPKEEPER, tools: ["order_snack"], onTool: (tool) => told.push(tool), ...options });
  return { call, socket, told };
}

const tests = {
  async the_shell_gets_the_list_of_the_page() {
    const { socket } = await startWithTool({ tools: ["order_snack", "add_note"] });
    assert.deepEqual(socket.messages, [{ type: "start", instructions: SHOPKEEPER, tools: ["order_snack", "add_note"] }]);
  },

  async a_wrong_list_is_an_error_before_the_call_starts() {
    const starting = ai.call({ instructions: SHOPKEEPER, tools: ["no_such"] });
    asked[0].allow();
    await until(() => sockets.length === 1);
    sockets[0].opens();
    sockets[0].says({ type: "ended", code: "wrong_tools", message: "沒有這個工具。" });
    await assert.rejects(starting, { code: "wrong_tools", message: "沒有這個工具。" });
    everythingIsOff();
  },

  async on_tool_gets_the_start_and_the_end_of_a_tool() {
    const { socket, told } = await startWithTool();
    socket.says({ type: "tool", ...TOOL, state: "started" });
    assert.equal(told.length, 1);   // at once, so the page can show 「正在使用：登記點心」
    socket.says({ type: "tool", ...TOOL, state: "done" });
    assert.deepEqual(told.map(({ name, title, state }) => ({ name, title, state })),
                     [{ ...TOOL, state: "started" }, { ...TOOL, state: "done" }]);
    assert.deepEqual(told.map(({ message }) => message), [undefined, undefined]);
  },

  async on_tool_gets_the_whole_reason_of_a_failure() {
    const { call, socket, told } = await startWithTool();
    socket.says({ type: "tool", ...TOOL, state: "started" });
    socket.says({ type: "tool", ...TOOL, state: "failed", message: REASON });
    assert.deepEqual({ ...told[1] }, { ...TOOL, state: "failed", message: REASON });
    assert.ok(await isOpen(call.finished));
  },

  async a_call_without_on_tool_goes_on() {
    const { call, socket } = await startWithTool({ onTool: undefined });
    socket.says({ type: "tool", ...TOOL, state: "started" });
    socket.says({ type: "tool", ...TOOL, state: "failed", message: REASON });
    assert.ok(await isOpen(call.finished));
    call.stop();   // the button still works
    socket.says({ type: "ended", ...STOPPED });
    assert.equal((await call.finished).code, "stopped");
    everythingIsOff();
  },
};

run(tests);
