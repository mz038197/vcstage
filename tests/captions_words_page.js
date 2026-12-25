// The languages and the keywords of ai.captions(), and the example of 即時字幕 at the top of stage/ai.js, for
// tests/test_ai_captions_words.py: node captions_words_page.js <ai.js> <test>
// The page and its fakes are in captions_page.js. The example runs as a student gets it: its HTML and its script.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const { ai, asked, everythingIsOff, page, plain, run, settle, sockets, until, STOPPED } = require("./captions_page.js");

const comment = fs.readFileSync(process.argv[2], "utf8").split("\nconst ai =")[0].replace(/\r/g, "");
const example = comment.split("// 例子（即時字幕）：\n")[1].split("\n").map((line) => line.replace(/^\/\/ {0,3}/, "")).join("\n");
const script = example.match(/<script>\n(.*?)<\/script>/s)[1];
const html = example.split("<script")[0];

/** The page of the example. It gives the elements by their id. */
function open() {
  const elements = {};
  for (const [, id, text] of html.matchAll(/<\w+ id="(\w+)"[^>]*>([^<]*)</g)) {
    elements[id] = page[id] = { textContent: text, disabled: false };
  }
  vm.runInContext(script, page);
  return elements;
}

/** The user clicks, allows the microphone, and VCStage starts. */
async function begin(elements) {
  const count = sockets.length;
  elements.captionButton.onclick();
  asked.at(-1).allow();
  await until(() => sockets.length > count);
  sockets.at(-1).opens();
  sockets.at(-1).says({ type: "started" });
  await until(() => elements.captionStatus.textContent.includes("正在聽"));
  return sockets.at(-1);
}

const shown = ({ captionText, captionDraft }) => [captionText.textContent, captionDraft.textContent];

const tests = {
  async the_languages_and_the_keywords_go_to_vcstage() {
    const starting = ai.captions({ languages: ["ja", "en"], keywords: ["九份"] });
    asked[0].allow();
    await until(() => sockets.length === 1);
    sockets[0].opens();
    assert.deepEqual(plain(sockets[0].messages), [{ type: "start", languages: ["ja", "en"], keywords: ["九份"] }]);
    sockets[0].says({ type: "ended", code: "wrong_languages", message: "語言不對。" });
    await assert.rejects(starting, { code: "wrong_languages", message: "語言不對。" });
    everythingIsOff();
  },

  async the_example_says_where_the_sound_goes_before_the_click() {
    open();
    assert.ok(html.includes("聲音會送到 AI 服務轉成字幕"));
    assert.ok(html.includes("等「正在聽」出現再說話"));   // the words before it are lost
    assert.match(html, /<span id="captionDraft" style="[^"]+">/);   // the draft looks different
    assert.doesNotMatch(html, /<span id="captionText"[^>]*(opacity|color)/);
    assert.deepEqual([asked.length, sockets.length], [0, 0]);   // only a click starts it
  },

  async the_example_shows_the_words_and_why_it_ended() {
    const elements = open();
    const socket = await begin(elements);
    assert.ok(elements.captionButton.disabled && !elements.stopCaptionButton.disabled);
    socket.says({ type: "words", text: "大家好。", draft: "我是" });
    assert.deepEqual(shown(elements), ["大家好。", "我是"]);
    elements.stopCaptionButton.onclick();
    assert.ok(!elements.captionStatus.textContent.includes("正在聽"));
    await until(() => socket.messages.length === 2);
    socket.says({ type: "words", text: "大家好。我是小明。", draft: "" });
    socket.says({ type: "ended", ...STOPPED });
    await settle();
    assert.deepEqual(shown(elements), ["大家好。我是小明。", ""]);
    assert.equal(elements.captionStatus.textContent, STOPPED.message);
    assert.ok(!elements.captionButton.disabled);
    elements.stopCaptionButton.onclick();   // it always works, also with nothing to stop
    assert.equal(elements.captionStatus.textContent, STOPPED.message);
  },

  async the_words_of_the_example_stay_after_an_error_and_a_new_start() {
    const elements = open();
    const socket = await begin(elements);
    socket.says({ type: "words", text: "第一次。", draft: "" });
    socket.says({ type: "ended", code: "network", message: "斷線了。" });
    await settle();
    assert.equal(elements.captionStatus.textContent, "斷線了。");
    assert.deepEqual(shown(elements), ["第一次。", ""]);
    const next = await begin(elements);
    assert.deepEqual(shown(elements), ["第一次。", ""]);
    next.says({ type: "words", text: "第二次。", draft: "還有" });
    assert.deepEqual(shown(elements), ["第一次。\n第二次。", "還有"]);
  },

  async the_example_stops_while_it_connects() {
    const elements = open();
    elements.captionButton.onclick();
    assert.ok(elements.captionButton.disabled && !elements.stopCaptionButton.disabled);
    elements.stopCaptionButton.onclick();
    await settle();
    assert.equal(elements.captionStatus.textContent, STOPPED.message);
    assert.ok(!elements.captionButton.disabled);
    asked[0].allow();
    await settle();
    everythingIsOff();
    assert.equal(sockets.length, 0);
  },

  async the_example_shows_why_it_did_not_start() {
    const elements = open();
    elements.captionButton.onclick();
    asked[0].refuse();
    await settle();
    assert.match(elements.captionStatus.textContent, /沒有麥克風的權限/);
    assert.ok(!elements.captionButton.disabled);
  },
};

run(tests);
