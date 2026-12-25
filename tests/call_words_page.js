// The example of 即時通話 at the top of stage/ai.js, for tests/test_ai_call_words.py: node call_words_page.js <ai.js> <test>
// The page and its fakes are in captions_page.js and call_page.js. The example runs as a student gets it: its HTML and its script.
// With "start_message" in place of a test, it prints what the example sends to VCStage.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const { ai, asked, everythingIsOff, page, plain, run, settle, sockets, until } = require("./captions_page.js");
const { STOPPED } = require("./call_page.js");

const comment = fs.readFileSync(process.argv[2], "utf8").split("\nconst ai =")[0].replace(/\r/g, "");
const example = comment.split("// 例子（即時通話）：\n")[1].split("\n").map((line) => line.replace(/^\/\/ {0,3}/, "")).join("\n");
const script = example.match(/<script>\n(.*?)<\/script>/s)[1];
const html = example.split("<script")[0];

const SNACK = { type: "tool", name: "order_snack", title: "登記點心" };
const HELLO = { who: "ai", text: "歡迎光臨！", done: true };
const ORDER = { who: "user", text: "我要一份布丁", done: false };

/** The page of the example. It gives the elements by their id. */
function open() {
  const elements = {};
  for (const [, id, text] of html.matchAll(/<\w+ id="(\w+)"[^>]*>([^<]*)</g)) {
    elements[id] = page[id] = { textContent: text, disabled: false };
  }
  vm.runInContext(script, page);
  return elements;
}

/** The user clicks, allows the microphone, and VCStage connects. */
async function begin(elements) {
  const count = sockets.length;
  elements.callButton.onclick();
  asked.at(-1).allow();
  await until(() => sockets.length > count);
  sockets.at(-1).opens();
  sockets.at(-1).says({ type: "started" });
  await until(() => elements.callStatus.textContent.includes("通話中"));
  return sockets.at(-1);
}

const canHangUp = ({ callButton, hangUpButton }) => callButton.disabled && !hangUpButton.disabled;

const tests = {
  async the_example_says_what_the_user_must_know_before_the_click() {
    open();
    for (const words of ["聲音會送到 AI 服務", "這是 AI 的聲音", "建議戴耳機"]) assert.ok(html.includes(words), words);
    assert.doesNotMatch(html, /hidden|disabled|display:/);
    assert.deepEqual([asked.length, sockets.length], [0, 0]);   // only a click starts it
  },

  async the_example_shows_the_words_of_both_sides_and_why_it_ended() {
    const elements = open();
    const socket = await begin(elements);
    assert.ok(canHangUp(elements));
    socket.says({ type: "words", turns: [HELLO] });
    socket.says({ type: "words", turns: [HELLO, ORDER] });
    assert.equal(elements.callWords.textContent, "店長：歡迎光臨！\n你：我要一份布丁");
    assert.match(html, /id="callWords" style="white-space: pre-wrap"/);   // one line for each turn
    elements.hangUpButton.onclick();
    everythingIsOff();
    await until(() => socket.messages.length === 2);
    socket.says({ type: "ended", ...STOPPED });
    await settle();
    assert.equal(elements.callStatus.textContent, STOPPED.message);
    assert.ok(!elements.callButton.disabled);
    elements.hangUpButton.onclick();   // it always works, also with nothing to end
    assert.equal(elements.callStatus.textContent, STOPPED.message);
  },

  async the_example_says_that_the_microphone_is_off_until_the_call_ended() {
    const byTheButton = ({ hangUpButton }) => hangUpButton.onclick();
    const byTwoClicks = async ({ hangUpButton }) => { hangUpButton.onclick(); await settle(); hangUpButton.onclick(); };
    const byOtherCode = () => ai.stopCall();
    const unplugged = () => asked.at(-1).track.onended();
    const elements = open();
    for (const end of [byTheButton, byTwoClicks, byOtherCode, unplugged]) {
      const socket = await begin(elements);
      await end(elements);
      await settle();
      assert.equal(elements.callStatus.textContent, "正在結束，麥克風已經關了。");
      assert.ok(canHangUp(elements));
      everythingIsOff();
      socket.says({ type: "ended", ...STOPPED });
      await settle();
      if (end === unplugged) assert.match(elements.callStatus.textContent, /麥克風中斷了/);
      else assert.equal(elements.callStatus.textContent, STOPPED.message);
      assert.ok(!elements.callButton.disabled);
    }
  },

  async the_example_shows_the_tool_that_the_ai_uses() {
    const elements = open();
    const socket = await begin(elements);
    socket.says({ ...SNACK, state: "started" });
    assert.equal(elements.toolStatus.textContent, "正在使用：登記點心");
    socket.says({ ...SNACK, state: "done" });
    assert.equal(elements.toolStatus.textContent, "");
    socket.says({ ...SNACK, state: "started" });
    socket.says({ ...SNACK, state: "failed", message: "tools/order_snack.py 第 6 行出錯。" });
    assert.equal(elements.toolStatus.textContent, "tools/order_snack.py 第 6 行出錯。");
    socket.says({ type: "ended", ...STOPPED });
    await settle();
    assert.equal(elements.toolStatus.textContent, "tools/order_snack.py 第 6 行出錯。");   // the student still needs it
  },

  async no_tool_is_in_use_after_the_end() {   // the end of a tool that still runs then does not come
    const elements = open();
    const socket = await begin(elements);
    socket.says({ ...SNACK, state: "started" });
    socket.says({ type: "ended", code: "network", message: "斷線了。" });
    await settle();
    assert.equal(elements.toolStatus.textContent, "");
    assert.equal(elements.callStatus.textContent, "斷線了。");
  },

  async the_ai_can_use_the_function_of_the_page() {
    const elements = open();
    const socket = await begin(elements);
    for (const [kind, shown, hidden] of [["冰的", ["布丁"], ["雞蛋糕"]], ["不知道", ["布丁", "雞蛋糕"], []]]) {
      socket.says({ type: "run_tool", id: kind, name: "show_menu", values: { kind } });
      await until(() => socket.messages.at(-1).id === kind);
      const { ok, result } = socket.messages.at(-1);
      assert.ok(ok);
      for (const snack of shown) assert.ok(elements.menu.textContent.includes(snack) && result.includes(snack));
      for (const snack of hidden) assert.ok(!elements.menu.textContent.includes(snack));
    }
  },

  async after_an_automatic_end_only_the_user_calls_again() {
    const elements = open();
    const socket = await begin(elements);
    socket.says({ type: "words", turns: [HELLO] });
    socket.says({ type: "ended", code: "no_activity", message: "連續 3 分鐘沒有人說話。" });
    await settle();
    assert.equal(elements.callStatus.textContent, "連續 3 分鐘沒有人說話。");
    assert.ok(elements.callWords.textContent.includes("歡迎光臨"));   // the words stay
    assert.equal(sockets.length, 1);
    await begin(elements);
    assert.equal(sockets.length, 2);
    assert.equal(elements.callWords.textContent, "");   // the AI does not know the call before
  },

  async the_example_hangs_up_while_it_connects() {
    const elements = open();
    elements.callButton.onclick();
    assert.ok(canHangUp(elements));
    elements.hangUpButton.onclick();
    await settle();
    assert.equal(elements.callStatus.textContent, STOPPED.message);
    assert.ok(!elements.callButton.disabled);
    asked[0].allow();
    await settle();
    everythingIsOff();
    assert.equal(sockets.length, 0);
  },

  async the_example_shows_why_it_did_not_start() {
    const elements = open();
    elements.callButton.onclick();
    asked[0].refuse();
    await settle();
    assert.match(elements.callStatus.textContent, /沒有麥克風的權限/);
    assert.ok(!elements.callButton.disabled);
  },
};

async function start_message() {
  const socket = await begin(open());
  console.log(JSON.stringify(plain(socket.messages[0])));
}

run({ ...tests, start_message });
