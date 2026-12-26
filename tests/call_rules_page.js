// The rules of 即時通話 in stage/ai.js, for tests/test_ai_call_page_rules.py: node call_rules_page.js <ai.js> <test>
// The page and its fakes are in captions_page.js. The rest of the browser is in captions_rules_page.js (語音輸入, 朗讀, the locks
// and the buttons) and in call_page.js (the sound of the AI).
const assert = require("node:assert/strict");
const { ai, asked, everythingIsOff, isOpen, page, plain, run, settle, sockets, start: startCaptions, until } = require("./captions_page.js");
const { BUSY, calls, click, clickWhilePreparing, end, GOES_ON, sounds, STOPS, useCode, useLocks } = require("./captions_rules_page.js");
const { SHOPKEEPER, start: startCall, STOPPED } = require("./call_page.js");

/** A call, and each list of words that the page got. */
async function start(options = {}) {
  const shown = [];
  const { call, socket } = await startCall({ instructions: SHOPKEEPER, onWords: (turns) => shown.push(plain(turns)), ...options });
  return { call, socket, shown };
}
const HELLO = { who: "ai", text: "歡迎光臨！", done: true };
const ORDER = { who: "user", text: "我要兩", done: false };
/** A 朗讀 that plays. */
async function startSpeech() {
  const speaking = ai.speak("歡迎");
  const count = calls.length;
  await until(() => calls.length > count);
  calls.at(-1).answer();
  return speaking;
}

const tests = {
  async the_page_gets_all_words_each_time() {
    const { socket, shown } = await start();
    socket.says({ type: "words", turns: [HELLO] });
    socket.says({ type: "words", turns: [HELLO, ORDER] });
    assert.deepEqual(shown, [[HELLO], [HELLO, ORDER]]);
  },

  async words_without_on_words_are_no_problem() {
    const { call, socket } = await start({ onWords: undefined });
    socket.says({ type: "words", turns: [HELLO] });
    assert.ok(await isOpen(call.finished));
  },

  async the_page_can_turn_the_words_off() {
    const { call, socket, shown } = await start({ words: false });
    assert.deepEqual(socket.messages, [{ type: "start", instructions: SHOPKEEPER, words: false }]);
    socket.closes();
    await call.finished;
    assert.deepEqual(shown, []);
  },

  async the_shell_gets_the_languages() {
    const { socket } = await start({ languages: ["ja", "zh-tw"] });
    assert.deepEqual(socket.messages, [{ type: "start", instructions: SHOPKEEPER, languages: ["ja", "zh-tw"] }]);
  },

  async when_vcstage_stops_the_words_stay_and_are_done() {
    const { call, socket, shown } = await start();
    socket.says({ type: "words", turns: [HELLO, ORDER] });
    socket.closes();
    assert.equal((await call.finished).code, "network");
    assert.deepEqual(shown.at(-1), [HELLO, { ...ORDER, done: true }]);
    everythingIsOff();
    assert.equal(sockets.length, 1);   // it does not call again by itself
  },

  async the_last_words_come_after_a_stop() {
    const { call, socket, shown } = await start();
    call.stop();
    socket.says({ type: "words", turns: [HELLO] });
    assert.deepEqual(await end(socket, call, STOPPED), STOPPED);
    assert.deepEqual(shown, [[HELLO]]);
  },

  async each_end_is_in_finished_and_the_user_can_call_again() {
    for (const code of ["time_limit_reached", "no_activity", "class_ended", "replaced", "not_open", "key_rejected", "network"]) {
      const { call, socket } = await start();
      assert.deepEqual(await end(socket, call, { code, message: "結束了。" }), { code, message: "結束了。" });
      everythingIsOff();
    }
  },

  async a_failure_before_the_start_is_an_error_with_a_code_and_a_message() {
    const starting = ai.call({ instructions: SHOPKEEPER });
    asked[0].allow();
    await until(() => sockets.length === 1);
    sockets[0].opens();
    sockets[0].says({ type: "ended", code: "not_open", message: "請問老師。" });
    const error = await starting.then(() => assert.fail("it started"), (e) => e);
    assert.ok(error instanceof page.Error);
    assert.deepEqual([error.code, error.message], ["not_open", "請問老師。"]);
    await start();
  },

  async each_problem_with_the_microphone_has_a_text() {
    for (const [name, code, words] of [["NotAllowedError", "microphone_blocked", "權限"],
                                       ["NotFoundError", "no_microphone", "找不到麥克風"],
                                       ["NotReadableError", "microphone_failed", "麥克風打不開"]]) {
      const starting = ai.call({ instructions: SHOPKEEPER });
      asked.at(-1).refuse(name);
      const error = await starting.then(() => assert.fail("it started"), (e) => e);
      assert.ok(error.code === code && error.message.includes(words), String(error));
    }
    page.window.isSecureContext = false;
    const error = await ai.call({ instructions: SHOPKEEPER }).then(() => assert.fail("it started"), (e) => e);
    assert.ok(error.code === "not_this_computer" && error.message.includes("即時通話"));
    assert.equal(sockets.length, 0);
  },

  // --- one microphone

  async a_call_captions_and_a_recording_do_not_work_together() {
    const { call, socket } = await start();
    for (const use of [ai.call, ai.captions, ai.listen]) await assert.rejects(use(), BUSY);
    assert.ok(await isOpen(call.finished));
    call.stop();
    for (const use of [ai.call, ai.captions, ai.listen]) await assert.rejects(use(), BUSY);   // the end did not come yet
    await end(socket, call, STOPPED);

    const { captions, socket: other } = await startCaptions();
    await assert.rejects(ai.call(), BUSY);
    await end(other, captions, { code: "network", message: "斷了。" });

    const listening = ai.listen();
    await assert.rejects(ai.call(), BUSY);
    asked.at(-1).allow();
    const text = (await listening).stop();
    await assert.rejects(ai.call(), BUSY);
    await until(() => calls.length === 1);
    calls[0].answer();
    await text;
    await start();
  },

  async after_a_failure_the_next_one_works() {
    for (const use of [ai.call, ai.captions, ai.call, ai.listen, ai.call]) {
      const failing = use();
      asked.at(-1).refuse();
      await assert.rejects(failing, { code: "microphone_blocked" });
    }
  },

  async another_tab_that_uses_the_microphone_makes_a_call_busy() {
    const locks = useLocks();
    locks.held = true;
    await assert.rejects(ai.call({ instructions: SHOPKEEPER }), BUSY);
    assert.equal(asked.length, 0);
    locks.free();
    const starting = ai.call({ instructions: SHOPKEEPER });
    await until(() => asked.length === 1);
    assert.ok(locks.held);   // so another tab is busy
    ai.stopCall();
    await starting;
    await until(() => !locks.held);
  },

  // --- 朗讀

  async a_call_stops_a_speech_that_plays_or_is_prepared() {
    const playing = await startSpeech();
    const preparing = ai.speak("第二個");
    await until(() => calls.length === 2);
    const calling = ai.call({ instructions: SHOPKEEPER });
    assert.equal(sounds[0].playing, false);
    assert.equal(calls[1].signal.aborted, true);
    await playing.finished;
    calls[1].answer();
    await (await preparing).finished;   // a stop is no failure
    assert.equal(sounds.length, 1);
    ai.stopCall();
    await calling;
  },

  async a_speech_is_busy_from_the_start_of_a_call_to_its_end() {
    const calling = ai.call({ instructions: SHOPKEEPER });
    await assert.rejects(ai.speak("歡迎"), BUSY);
    ai.stopCall();
    await calling;
    const { call, socket } = await start();
    await assert.rejects(ai.speak("歡迎"), BUSY);
    assert.equal(calls.length, 0);
    await end(socket, call, STOPPED);
    await startSpeech();
    assert.equal(sounds[0].playing, true);
  },

  async a_call_that_is_busy_does_not_stop_a_speech() {
    await startCaptions();
    await startSpeech();
    await assert.rejects(ai.call({ instructions: SHOPKEEPER }), BUSY);
    assert.equal(sounds[0].playing, true);
  },

  async a_decision_works_during_a_call() {
    await start();
    page.fetch = async (path) => ({ ok: true, json: async () => ({ answer: path, confidence: 1 }) });
    assert.equal((await ai.yesNo("幾點開？", "這是問題嗎？")).answer, "/api/ai/decide");
  },

  // --- the stop buttons of pages from before ai.stopSpeaking()

  async an_old_stop_button_does_not_end_a_call() {
    const old = await startSpeech();
    const { call, socket } = await start();
    await click("stopButton", "停止", () => old.stop());
    await click("quiet", "停止朗讀", () => ai.stopSpeaking());
    assert.ok(await isOpen(call.finished));
    assert.equal(socket.messages.length, 1);
    assert.equal(asked[0].track.readyState, "live");
  },

  async an_old_stop_button_works_in_a_page_with_calls() {
    useCode("callButton.onclick = () => ai.call({ instructions }); hangUp.onclick = () => ai.stopCall();");
    await clickWhilePreparing({}, STOPS);
  },

  async an_old_stop_button_works_after_a_call() {
    const { call, socket } = await start();
    await end(socket, call, STOPPED);
    await clickWhilePreparing({}, STOPS);
  },

  async the_button_that_ends_a_call_does_not_stop_a_speech() {
    await clickWhilePreparing({ id: "hangUp", label: "停止通話", onclick: () => ai.stopCall() }, GOES_ON);
  },
};

run(tests);
