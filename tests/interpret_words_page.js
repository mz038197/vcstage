// The example of 即時口譯 at the top of stage/ai.js, for tests/test_ai_interpret_words.py: node interpret_words_page.js <ai.js> <test>
// The page and its fakes are in captions_page.js and interpret_page.js. The example runs as a student gets it: its HTML and its script.
// With "start_messages" in place of a test, it prints what the two buttons of the example send to VCStage.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const { asked, everythingIsOff, page, plain, run, settle, sockets, until } = require("./captions_page.js");
const { playing, second, STOPPED, stopWasSent, translates } = require("./interpret_page.js");

const comment = fs.readFileSync(process.argv[2], "utf8").split("\nconst ai =")[0].replace(/\r/g, "");
const example = comment.split("// 例子（即時口譯）：\n")[1].split("\n").map((line) => line.replace(/^\/\/ {0,3}/, "")).join("\n");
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

/** The user clicks one direction, allows the microphone, and VCStage starts. */
async function begin(elements, button = "toEnglishButton") {
  const count = sockets.length;
  elements[button].onclick();
  asked.at(-1).allow();
  await until(() => sockets.length > count);
  sockets.at(-1).opens();
  assert.ok(!elements.interpretStatus.textContent.includes("正在口譯"));   // what the user says now is lost
  sockets.at(-1).says({ type: "started" });
  await until(() => elements.interpretStatus.textContent === "正在口譯");
  return sockets.at(-1);
}

const says = (socket, text) => socket.says({ type: "words", text, original: "" });
const canOnlyStop = ({ toEnglishButton, toChineseButton, stopInterpretButton }) =>
  toEnglishButton.disabled && toChineseButton.disabled && !stopInterpretButton.disabled;
const canStart = ({ toEnglishButton, toChineseButton }) => !toEnglishButton.disabled && !toChineseButton.disabled;

const tests = {
  async the_example_says_what_the_user_must_know_before_the_click() {
    open();
    assert.ok(html.includes("聲音會送到 AI 服務翻譯。翻譯是 AI 語音，會模仿說話的人的語氣。"));
    assert.ok(html.includes("戴耳機") && html.includes("請等「正在口譯」出現再說話"));
    assert.doesNotMatch(html, /hidden|disabled|display:/);
    assert.deepEqual([asked.length, sockets.length], [0, 0]);   // only a click starts it
  },

  async the_example_shows_the_translation_and_why_it_ended() {
    const elements = open();
    const socket = await begin(elements);
    assert.ok(canOnlyStop(elements));
    says(socket, "Welcome");
    says(socket, "Welcome to Jiufen.");
    assert.equal(elements.interpretText.textContent, "Welcome to Jiufen.");
    socket.says({ type: "ended", code: "no_words", message: "連續 3 分鐘沒有新的譯文。" });
    await settle();
    assert.equal(elements.interpretStatus.textContent, "連續 3 分鐘沒有新的譯文。");
    assert.equal(elements.interpretText.textContent, "Welcome to Jiufen.");
    assert.ok(canStart(elements));
    assert.equal(sockets.length, 1);   // only the user starts it again
    everythingIsOff();
  },

  async the_first_stop_lets_the_last_sentence_play_and_the_second_one_is_silent() {
    for (const presses of [1, 2]) {
      const elements = open();
      const socket = await begin(elements);
      translates(socket, second());
      elements.stopInterpretButton.onclick();
      await stopWasSent(socket);
      assert.match(elements.interpretStatus.textContent, /最後一句.*再按一次/);
      assert.ok(canOnlyStop(elements));
      assert.equal(playing().length, 1);
      if (presses === 2) {
        elements.stopInterpretButton.onclick();
        assert.equal(playing().length, 0);
      } else {
        says(socket, "Goodbye.");
        socket.says({ type: "ended", ...STOPPED });
        await settle();
        assert.ok(canOnlyStop(elements));   // its sound still plays
        playing()[0].ends();
        assert.ok(elements.interpretText.textContent.endsWith("Goodbye."));
      }
      await settle();
      assert.equal(elements.interpretStatus.textContent, STOPPED.message);
      assert.ok(canStart(elements));
      everythingIsOff();
      elements.stopInterpretButton.onclick();   // it always works, also with nothing to stop
      assert.equal(elements.interpretStatus.textContent, STOPPED.message);
    }
  },

  async after_an_automatic_end_the_example_does_not_say_that_it_still_listens() {
    for (const presses of [0, 1, 2]) {
      const elements = open();
      const socket = await begin(elements);
      translates(socket, second());
      socket.says({ type: "ended", code: "time_limit_reached", message: "到 15 分鐘了。" });
      await until(() => asked.at(-1).track.readyState === "ended");
      await settle();
      assert.equal(playing().length, 1);
      assert.match(elements.interpretStatus.textContent, /麥克風已經關了/);
      assert.doesNotMatch(elements.interpretStatus.textContent, /正在口譯|再按一次/);   // one click does not end the sound
      assert.ok(canOnlyStop(elements));
      if (presses) {
        elements.stopInterpretButton.onclick();
        await settle();
        assert.equal(playing().length, 1);
        assert.match(elements.interpretStatus.textContent, /最後一句.*再按一次/);
      }
      if (presses === 2) elements.stopInterpretButton.onclick();
      else playing()[0].ends();
      await settle();
      assert.equal(playing().length, 0);
      assert.equal(elements.interpretStatus.textContent, "到 15 分鐘了。");
      assert.ok(canStart(elements));
      everythingIsOff();
    }
  },

  async each_direction_has_a_button_and_the_text_before_it_stays() {
    const elements = open();
    const first = await begin(elements, "toEnglishButton");
    says(first, "Welcome.");
    first.says({ type: "ended", ...STOPPED });
    await settle();
    const other = await begin(elements, "toChineseButton");
    assert.ok(canOnlyStop(elements));
    says(other, "謝謝");
    says(other, "謝謝你。");
    assert.equal(elements.interpretText.textContent, "Welcome.\n謝謝你。");
    assert.match(html, /id="interpretText" style="white-space: pre-wrap"/);   // the second one is on a line of its own
  },

  async the_example_stops_while_it_waits() {
    const elements = open();
    elements.toEnglishButton.onclick();
    assert.ok(canOnlyStop(elements));
    elements.stopInterpretButton.onclick();
    await settle();
    assert.equal(elements.interpretStatus.textContent, STOPPED.message);
    assert.ok(canStart(elements));
    asked[0].allow();
    await settle();
    everythingIsOff();
    assert.equal(sockets.length, 0);
  },

  async the_example_shows_why_it_did_not_start() {
    const elements = open();
    elements.toChineseButton.onclick();
    asked[0].refuse();
    await settle();
    assert.match(elements.interpretStatus.textContent, /沒有麥克風的權限/);
    assert.ok(canStart(elements));
  },
};

async function start_messages() {
  const messages = [];
  for (const button of ["toEnglishButton", "toChineseButton"]) {
    const elements = open();
    const socket = await begin(elements, button);
    messages.push(...socket.messages);
    socket.says({ type: "ended", ...STOPPED });
    await settle();
  }
  console.log(JSON.stringify(plain(messages)));
}

run({ ...tests, start_messages });
