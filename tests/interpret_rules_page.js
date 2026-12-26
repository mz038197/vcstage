// The rules of 即時口譯 in stage/ai.js, for tests/test_ai_interpret_page_rules.py: node interpret_rules_page.js <ai.js> <test>
// The page and its fakes are in captions_page.js. The rest of the browser is in captions_rules_page.js (語音輸入, 朗讀, the locks
// and the buttons) and in interpret_page.js (the speaker).
const assert = require("node:assert/strict");
const { ai, asked, everythingIsOff, isOpen, page, run, sockets, start: startCaptions, until } = require("./captions_page.js");
const { BUSY, calls, click, clickWhilePreparing, end, GOES_ON, sounds, STOPS, useCode, useLocks } = require("./captions_rules_page.js");
const { playing, second, start, STOPPED, stopWasSent, translates } = require("./interpret_page.js");

/** ai.call() with a user who allows the microphone and a VCStage that connects. */
async function startCall() {
  const starting = ai.call({ instructions: "你是店長。" });
  asked.at(-1).allow();
  const count = sockets.length;
  await until(() => sockets.length > count);
  const socket = sockets.at(-1);
  socket.opens();
  socket.says({ type: "started" });
  return { call: await starting, socket };
}
/** A 朗讀 that plays. */
async function startSpeech() {
  const speaking = ai.speak("歡迎");
  const count = calls.length;
  await until(() => calls.length > count);
  calls.at(-1).answer();
  return speaking;
}
const failed = (starting) => starting.then(() => assert.fail("it started"), (e) => e);

const tests = {
  async each_end_is_in_finished_the_text_stays_and_it_can_start_again() {
    for (const code of ["time_limit_reached", "no_words", "class_ended", "replaced", "not_open", "key_rejected", "network"]) {
      const { interpreting, socket, shown } = await start();
      socket.says({ type: "words", text: "Welcome", original: "" });
      assert.deepEqual(await end(socket, interpreting, { code, message: "停止了。" }), { code, message: "停止了。" });
      assert.deepEqual(shown, [{ text: "Welcome", original: "" }]);
      everythingIsOff();
    }
    assert.equal(sockets.length, 7);   // it does not start again by itself
  },

  async when_vcstage_stops_the_text_stays_and_nothing_connects_again() {
    const { interpreting, socket, shown } = await start();
    socket.says({ type: "words", text: "Welcome", original: "" });
    socket.closes();
    const { code, message } = await interpreting.finished;
    assert.ok(code === "network" && message.includes("終端機"));
    assert.deepEqual(shown, [{ text: "Welcome", original: "" }]);
    everythingIsOff();
    assert.equal(sockets.length, 1);
  },

  async a_failure_before_the_start_is_an_error_with_a_code_and_a_message() {
    const starting = ai.interpret();
    asked[0].allow();
    await until(() => sockets.length === 1);
    sockets[0].opens();
    sockets[0].says({ type: "ended", code: "not_open", message: "請問老師。" });
    const error = await failed(starting);
    assert.ok(error instanceof page.Error);
    assert.deepEqual([error.code, error.message], ["not_open", "請問老師。"]);
    await start();
  },

  // --- the microphone

  async each_problem_with_the_microphone_has_a_text() {
    for (const [name, code, words] of [["NotAllowedError", "microphone_blocked", "權限"],
                                       ["NotFoundError", "no_microphone", "找不到麥克風"],
                                       ["NotReadableError", "microphone_failed", "麥克風打不開"]]) {
      const starting = ai.interpret();
      asked.at(-1).refuse(name);
      const error = await failed(starting);
      assert.ok(error.code === code && error.message.includes(words), String(error));
    }
    page.window.isSecureContext = false;
    const error = await failed(ai.interpret());
    assert.ok(error.code === "not_this_computer" && error.message.includes("即時口譯") && error.message.includes("127.0.0.1"));
    assert.equal(sockets.length, 0);
  },

  async when_the_microphone_is_unplugged_the_last_translation_still_comes() {
    const { interpreting, socket, shown } = await start();
    asked[0].track.onended();
    await stopWasSent(socket);
    socket.says({ type: "words", text: "Goodbye.", original: "" });
    const { code, message } = await end(socket, interpreting, STOPPED);
    assert.ok(code === "microphone_lost" && message.includes("麥克風中斷了") && message.includes("即時口譯"));
    assert.deepEqual(shown, [{ text: "Goodbye.", original: "" }]);
    everythingIsOff();
  },

  async when_the_microphone_is_unplugged_before_the_start_it_is_an_error() {
    const starting = ai.interpret();
    asked[0].allow();
    await until(() => sockets.length === 1);
    asked[0].track.onended();
    await assert.rejects(starting, { code: "microphone_lost" });
    assert.equal(sockets[0].readyState, 3);
    everythingIsOff();
  },

  // --- one microphone

  async it_does_not_work_together_with_captions_a_call_or_a_recording() {
    const { interpreting, socket } = await start();
    for (const use of [ai.interpret, ai.captions, ai.call, ai.listen]) await assert.rejects(use(), BUSY);
    interpreting.stop();
    for (const use of [ai.interpret, ai.captions, ai.call, ai.listen]) await assert.rejects(use(), BUSY);   // the end did not come yet
    await end(socket, interpreting, STOPPED);

    const { captions, socket: words } = await startCaptions();
    await assert.rejects(ai.interpret(), BUSY);
    await end(words, captions, { code: "network", message: "斷了。" });

    const { call, socket: line } = await startCall();
    await assert.rejects(ai.interpret(), BUSY);
    await end(line, call, { code: "stopped", message: "結束了。" });

    const listening = ai.listen();
    await assert.rejects(ai.interpret(), BUSY);
    asked.at(-1).allow();
    const text = (await listening).stop();
    await assert.rejects(ai.interpret(), BUSY);
    await until(() => calls.length === 1);
    calls[0].answer();
    await text;
    await start();
  },

  async after_a_failure_the_next_one_works() {
    for (const use of [ai.interpret, ai.captions, ai.interpret, ai.call, ai.interpret, ai.listen, ai.interpret]) {
      const failing = use();
      asked.at(-1).refuse();
      await assert.rejects(failing, { code: "microphone_blocked" });
    }
  },

  async another_tab_that_uses_the_microphone_makes_it_busy() {
    const locks = useLocks();
    locks.held = true;
    await assert.rejects(ai.interpret(), BUSY);
    assert.equal(asked.length, 0);
    locks.free();
    const starting = ai.interpret();
    await until(() => asked.length === 1);
    assert.ok(locks.held);   // so another tab is busy
    ai.stopInterpreting();
    await starting;
    await until(() => !locks.held);
  },

  // --- 朗讀

  async it_stops_a_speech_that_plays_or_is_prepared() {
    const plays = await startSpeech();
    const preparing = ai.speak("第二個");
    await until(() => calls.length === 2);
    const starting = ai.interpret();
    assert.equal(sounds[0].playing, false);
    assert.equal(calls[1].signal.aborted, true);
    await plays.finished;
    calls[1].answer();
    await (await preparing).finished;   // a stop is no failure
    assert.equal(sounds.length, 1);
    ai.stopInterpreting();
    await starting;
  },

  async a_speech_is_busy_from_the_start_to_the_end_of_the_last_translation() {
    const starting = ai.interpret();
    await assert.rejects(ai.speak("歡迎"), BUSY);
    ai.stopInterpreting();
    await starting;
    const { interpreting, socket } = await start();
    translates(socket, second());
    await assert.rejects(ai.speak("歡迎"), BUSY);
    socket.says({ type: "ended", ...STOPPED });
    await assert.rejects(ai.speak("歡迎"), BUSY);   // the last translation still plays
    assert.equal(calls.length, 0);
    playing()[0].ends();
    await interpreting.finished;
    await startSpeech();
    assert.equal(sounds[0].playing, true);
  },

  async one_that_is_busy_does_not_stop_a_speech() {
    await startCaptions();
    await startSpeech();
    await assert.rejects(ai.interpret(), BUSY);
    assert.equal(sounds[0].playing, true);
  },

  // --- the stop buttons of pages from before ai.stopSpeaking()

  async an_old_stop_button_does_not_end_it() {
    const old = await startSpeech();
    const { interpreting, socket } = await start();
    await click("stopButton", "停止", () => old.stop());
    await click("quiet", "停止朗讀", () => ai.stopSpeaking());
    assert.ok(await isOpen(interpreting.finished));
    assert.equal(socket.messages.length, 1);
    assert.equal(asked[0].track.readyState, "live");
  },

  async an_old_stop_button_works_in_a_page_with_it() {
    useCode("start.onclick = () => ai.interpret({ onText }); end.onclick = () => ai.stopInterpreting();");
    await clickWhilePreparing({}, STOPS);
  },

  async an_old_stop_button_works_after_it() {
    const { interpreting, socket } = await start();
    await end(socket, interpreting, STOPPED);
    await clickWhilePreparing({}, STOPS);
  },

  async the_button_that_ends_it_does_not_stop_a_speech() {
    await clickWhilePreparing({ id: "endButton", label: "停止口譯", onclick: () => ai.stopInterpreting() }, GOES_ON);
  },
};

run(tests);
