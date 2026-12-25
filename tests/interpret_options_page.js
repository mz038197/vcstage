// The options of ai.interpret() in stage/ai.js, for tests/test_ai_interpret_page_options.py:
// node interpret_options_page.js <ai.js> <test>. The page and its fakes are in captions_page.js and interpret_page.js.
const assert = require("node:assert/strict");
const { ai, asked, everythingIsOff, isOpen, plain, run, sockets, until } = require("./captions_page.js");
const { playing, second, speakers, start, STOPPED, stopWasSent, translates } = require("./interpret_page.js");

const tests = {
  async vcstage_gets_the_options_of_the_page() {
    for (const options of [{ to: "ja" }, { sound: false }, { original: true }, { to: "zh-tw", sound: true, original: false }]) {
      const { interpreting, socket } = await start(options);
      assert.deepEqual(socket.messages, [{ type: "start", ...options }]);
      socket.says({ type: "ended", ...STOPPED });
      await interpreting.finished;
    }
  },

  async the_page_gets_the_original_words() {
    const { shown, socket } = await start({ original: true });
    socket.says({ type: "words", text: "", original: "歡迎" });
    socket.says({ type: "words", text: "Welcome", original: "歡迎" });
    assert.deepEqual(shown, [{ text: "", original: "歡迎" }, { text: "Welcome", original: "歡迎" }]);
  },

  async with_the_sound_off_nothing_plays_and_the_words_come() {
    const { interpreting, shown, socket } = await start({ sound: false });
    translates(socket, second());   // VCStage does not send it. A page does not play it either
    socket.says({ type: "words", text: "Hello", original: "" });
    assert.equal(speakers.length, 0);
    interpreting.stop();
    await stopWasSent(socket);
    assert.ok(await isOpen(interpreting.finished));
    socket.says({ type: "words", text: "Hello. Goodbye.", original: "" });
    socket.says({ type: "ended", ...STOPPED });
    assert.deepEqual(plain(await interpreting.finished), STOPPED);
    assert.deepEqual(shown.map(({ text }) => text), ["Hello", "Hello. Goodbye."]);
    everythingIsOff();
  },

  async with_the_sound_off_the_second_stop_also_ends_at_once() {
    const { interpreting, socket } = await start({ sound: false });
    interpreting.stop();
    await stopWasSent(socket);
    ai.stopInterpreting();
    assert.deepEqual(plain(await interpreting.finished), STOPPED);
    assert.equal(socket.readyState, 3);
    everythingIsOff();
  },

  async with_the_sound_on_it_plays() {
    const { socket } = await start({ to: "ja", sound: true });
    translates(socket, second());
    assert.equal(playing().length, 1);
  },

  async a_language_that_vcstage_refuses_is_an_error() {
    const starting = ai.interpret({ to: "th" });
    asked[0].allow();
    await until(() => sockets.length === 1);
    sockets[0].opens();
    const message = "不能翻成「th」這個語言。to 可以寫：en（英文）。";
    sockets[0].says({ type: "ended", code: "unknown_language", message });
    await assert.rejects(starting, { code: "unknown_language", message });
    everythingIsOff();
  },
};

run(tests);
