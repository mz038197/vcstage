// The rules of 即時字幕 in stage/ai.js, for tests/test_ai_captions_page_rules.py: node captions_rules_page.js <ai.js> <test>
// The page and its fakes are in captions_page.js. Here it also has 語音輸入, 朗讀 and the locks of the browser.
const assert = require("node:assert/strict");
const { ai, asked, clickListeners, everythingIsOff, page, plain, run, settle, sockets, start, until, STOPPED } =
  require("./captions_page.js");

const BUSY = { code: "busy", message: "上一個還沒做完，請等一下。" };
const calls = [];   // each fetch: { path, signal, answer() }
page.fetch = (path, { signal }) => new Promise((resolve) => {
  calls.push({ path, signal, answer: () => resolve({ ok: true, json: async () => ({ text: "一杯紅茶" }), blob: async () => ({}) }) });
});
page.MediaRecorder = class {
  constructor() { this.state = "inactive"; this.mimeType = "audio/webm"; }
  start() { this.state = "recording"; }
  stop() { this.state = "inactive"; setImmediate(() => this.onstop()); }
};
const sounds = [];
page.Audio = class {
  constructor() { sounds.push(this); }
  async play() { this.playing = true; }
  pause() { this.playing = false; }
};

/** The locks of a browser. Another tab can have the lock: held = true. */
function useLocks() {
  const locks = {
    held: false,
    waiting: [],
    request(name, { signal }, use) {
      assert.equal(name, "vcstage-microphone");
      return new Promise((resolve, reject) => {
        const go = async () => { this.held = true; await use({}); this.free(); resolve(); };
        if (!this.held) return setImmediate(go);
        this.waiting.push(go);
        signal.addEventListener("abort", () => {
          this.waiting = this.waiting.filter((one) => one !== go);
          reject(new DOMException("aborted", "AbortError"));
        });
      });
    },
    free() { this.held = false; this.waiting.shift()?.(); },
  };
  page.navigator.locks = locks;
  return locks;
}

/** A click, and the time that ai.js needs after it. */
async function click(id, textContent, onclick) {
  const button = { id, textContent, closest: () => button, getAttribute: () => null };
  clickListeners.forEach((listener) => listener({ target: button }));
  onclick?.();
  await settle();
}

/** The code that the student wrote in the page: ai.js looks if it has 即時字幕. */
const useCode = (code) => { page.document.scripts = [{ textContent: "" }, { textContent: code }]; };
const STOPS = true, GOES_ON = false;
/** A click on a stop button while a 朗讀 is in preparation: does the 朗讀 stop? */
async function clickWhilePreparing({ id = "stopButton", label = "停止", onclick }, stops) {
  const speaking = ai.speak("歡迎");
  await until(() => calls.length === 1);
  await click(id, label, onclick);
  assert.equal(calls[0].signal.aborted, stops);
  calls[0].answer();
  await speaking;
  assert.deepEqual(sounds.map(({ playing }) => playing), stops ? [] : [true]);
}

async function end(socket, captions, message = STOPPED) {
  socket.says({ type: "ended", ...message });
  return plain(await captions.finished);
}

const tests = {
  async a_second_one_is_busy_and_the_first_one_goes_on() {
    const { captions, socket } = await start();
    await assert.rejects(ai.captions(), BUSY);
    assert.equal(asked.length, 1);   // no second question for the microphone
    assert.equal(asked[0].track.readyState, "live");
    await end(socket, captions);
    await start();
  },

  async two_calls_in_the_same_moment() {
    const first = ai.captions();
    await assert.rejects(ai.captions(), BUSY);
    await assert.rejects(ai.listen(), BUSY);
    ai.stopCaptions();
    await first;
    const recording = ai.listen();
    await assert.rejects(ai.captions(), BUSY);
    asked.at(-1).allow();
    await recording;
  },

  async a_recording_and_captions_do_not_work_together() {
    const recording = ai.listen();
    asked[0].allow();
    const { stop } = await recording;
    await assert.rejects(ai.captions(), BUSY);   // VCStage does not know of the recording yet
    const text = stop();
    await until(() => calls.length === 1);
    await assert.rejects(ai.captions(), BUSY);
    calls[0].answer();
    assert.equal(await text, "一杯紅茶");
    const { captions, socket } = await start();
    await assert.rejects(ai.listen(), BUSY);
    captions.stop();
    await assert.rejects(ai.listen(), BUSY);   // the last words did not come yet
    await end(socket, captions);
    const next = ai.listen();
    asked.at(-1).allow();
    await next;
  },

  async after_a_failure_the_next_one_works() {
    for (const use of [ai.captions, ai.listen]) {
      const failing = use();
      asked.at(-1).refuse();
      await assert.rejects(failing, { code: "microphone_blocked" });
    }
    const { captions, socket } = await start();
    assert.equal((await end(socket, captions, { code: "network", message: "斷了。" })).code, "network");
    await start();
  },

  async another_tab_that_uses_the_microphone_makes_it_busy() {
    const locks = useLocks();
    locks.held = true;
    await assert.rejects(ai.captions(), BUSY);
    await assert.rejects(ai.listen(), BUSY);
    assert.equal(asked.length, 0);
    locks.free();
    for (const use of [ai.captions, ai.listen]) {   // a failure frees it
      const starting = use();
      const count = asked.length;
      await until(() => asked.length > count);
      assert.ok(locks.held);
      asked.at(-1).refuse();
      await assert.rejects(starting, { code: "microphone_blocked" });
      await until(() => !locks.held);
    }
  },

  async the_lock_is_free_after_a_stop_and_after_the_end() {
    const locks = useLocks();
    const stopped = ai.captions();
    ai.stopCaptions();   // before the browser gave the lock
    await stopped;
    await settle();
    assert.deepEqual([locks.held, asked.length], [false, 0]);

    const starting = ai.captions();
    await until(() => asked.length === 1);
    asked[0].allow();
    await until(() => sockets.length === 1);
    sockets[0].opens();
    sockets[0].says({ type: "started" });
    const captions = await starting;
    assert.ok(locks.held);
    await end(sockets[0], captions);
    const again = ai.captions();   // at once: it waits for the lock a moment
    await until(() => asked.length === 2);
    ai.stopCaptions();
    await again;
    asked[1].allow();

    const recording = ai.listen();
    await until(() => asked.length === 3);
    asked[2].allow();
    const text = (await recording).stop();
    await until(() => calls.length === 1);
    assert.ok(locks.held);
    calls[0].answer();
    await text;
    await until(() => !locks.held);
  },

  async a_browser_that_does_not_give_locks_still_works() {
    page.navigator.locks = { request: async () => { throw new DOMException("no", "SecurityError"); } };
    const starting = ai.captions();
    await until(() => asked.length === 1);
    ai.stopCaptions();
    await starting;
  },

  // The table of the stop buttons in VC-604: a click while a 朗讀 is in preparation. Rows 1 to 4, 「停止計時」 of row 15
  // and row 17 are in speech_page.js: they need no 即時字幕.
  async row_5_stop_captions_before_the_first_captions() {
    useCode("stop.onclick = () => ai.stopCaptions();");
    await clickWhilePreparing({ onclick: () => ai.stopCaptions() }, GOES_ON);
  },

  async row_6_stop_captions_while_it_connects() {
    const starting = ai.captions();
    await clickWhilePreparing({ onclick: () => ai.stopCaptions() }, GOES_ON);
    assert.equal((await (await starting).finished).code, "stopped");
  },

  async row_7_the_page_has_no_captions_object_while_it_connects() {
    let captions = null;
    ai.captions().then((one) => { captions = one; });
    await clickWhilePreparing({ onclick: () => captions?.stop() }, GOES_ON);
  },

  async row_8_a_stop_while_captions_run() {
    const { captions, socket } = await start();
    await clickWhilePreparing({ onclick: () => captions.stop() }, GOES_ON);
    assert.deepEqual(await end(socket, captions), STOPPED);
  },

  async row_9_a_stop_after_the_page_did_something_else() {
    const { captions, socket } = await start();
    await clickWhilePreparing({ onclick: async () => { await settle(5); captions.stop(); } }, GOES_ON);
    assert.deepEqual(await end(socket, captions), STOPPED);
  },

  async row_10_a_stop_after_captions_ended_by_themselves() {
    const { captions, socket } = await start();
    await end(socket, captions, { code: "no_words", message: "停止了。" });
    await clickWhilePreparing({ onclick: () => captions.stop() }, GOES_ON);
  },

  async row_11_a_click_that_calls_nothing_after_captions_ended() {
    const { captions, socket } = await start();
    await end(socket, captions, { code: "no_words", message: "停止了。" });
    await clickWhilePreparing({}, GOES_ON);
  },

  async row_12_stop_speaking_in_a_page_with_captions() {
    await start();
    await clickWhilePreparing({ onclick: () => ai.stopSpeaking() }, STOPS);
  },

  async row_13_the_old_stop_button_of_a_speech_in_a_page_with_captions() {
    const { captions } = await start();
    const sound = null;   // an old page: it has no sound yet
    await clickWhilePreparing({ onclick: () => sound?.stop() }, GOES_ON);
    assert.ok(await Promise.race([captions.finished.then(() => false), settle().then(() => true)]));
  },

  async the_old_stop_button_works_while_the_speech_plays_in_a_page_with_captions() {   // row 13 is only the preparation
    await start();
    const speaking = ai.speak("歡迎");
    await until(() => calls.length === 1);
    calls[0].answer();
    const sound = await speaking;
    assert.equal(sounds[0].playing, true);
    await click("stopButton", "停止", () => sound?.stop());
    assert.equal(sounds[0].playing, false);
    await sound.finished;
  },

  async row_14_an_empty_captions_object_before_the_first_captions() {
    useCode("start.onclick = async () => { captions = await ai.captions({ onText }); };");
    const captions = null;
    await clickWhilePreparing({ onclick: () => captions?.stop() }, GOES_ON);
  },

  async row_16_stop_captions_after_the_page_did_something_else() {
    useCode("stop.onclick = async () => { await save(); ai.stopCaptions(); };");
    await clickWhilePreparing({ onclick: async () => { await settle(5); ai.stopCaptions(); } }, GOES_ON);
  },

  async row_18_code_in_a_file_of_its_own_before_the_first_captions() {   // ai.js cannot see that the page has them
    page.document.scripts = [{ src: "/stage/page.js", textContent: "" }];
    await clickWhilePreparing({ onclick: () => ai.stopCaptions() }, STOPS);
  },

  async row_15_a_label_for_something_else() {
    await clickWhilePreparing({ id: "captionStop", label: "停止字幕" }, GOES_ON);
  },

  async each_problem_with_the_microphone_has_a_text() {
    for (const [name, code, words] of [["NotAllowedError", "microphone_blocked", "權限"],
                                       ["NotFoundError", "no_microphone", "找不到麥克風"],
                                       ["NotReadableError", "microphone_failed", "麥克風打不開"]]) {
      const starting = ai.captions();
      asked.at(-1).refuse(name);
      const error = await starting.then(() => assert.fail("it started"), (e) => e);
      assert.ok(error instanceof page.Error && error.code === code && error.message.includes(words), String(error));
    }
    assert.equal(sockets.length, 0);
  },

  async an_address_that_is_not_safe_names_the_function() {
    page.window.isSecureContext = false;
    for (const [use, name, other] of [[ai.captions, "即時字幕", "語音輸入"], [ai.listen, "語音輸入", "即時字幕"]]) {
      const error = await use().then(() => assert.fail("it started"), (e) => e);
      assert.equal(error.code, "not_this_computer");
      assert.ok(error.message.includes(name) && !error.message.includes(other) && error.message.includes("127.0.0.1"));
    }
  },

  async when_the_microphone_is_unplugged_the_last_words_still_come() {
    const { captions, socket, shown } = await start();
    asked[0].track.readyState = "ended";
    asked[0].track.onended();
    await until(() => socket.messages.length === 2);
    assert.deepEqual(socket.sent.at(-1), { type: "stop" });
    socket.says({ type: "words", text: "最後一句。", draft: "" });
    const { code, message } = await end(socket, captions);
    assert.equal(code, "microphone_lost");
    assert.ok(message.includes("麥克風中斷了"));
    assert.deepEqual(shown, [{ text: "最後一句。", draft: "" }]);
    everythingIsOff();
  },

  async when_the_microphone_is_unplugged_before_the_start_it_is_an_error() {
    const starting = ai.captions();
    asked[0].allow();
    await until(() => sockets.length === 1);
    asked[0].track.onended();
    await assert.rejects(starting, { code: "microphone_lost" });
    assert.equal(sockets[0].readyState, 3);
    everythingIsOff();
  },

  async the_end_of_the_microphone_after_a_stop_is_a_stop() {
    const { captions, socket } = await start();
    captions.stop();
    asked[0].track.onended();
    assert.deepEqual(await end(socket, captions), STOPPED);
  },

  async an_automatic_stop_is_in_finished_and_it_can_start_again() {
    for (const code of ["time_limit_reached", "no_words"]) {
      const { captions, socket, shown } = await start();
      socket.says({ type: "words", text: "說過的話", draft: "" });
      assert.deepEqual(await end(socket, captions, { code, message: "時間到了。" }), { code, message: "時間到了。" });
      assert.deepEqual(shown, [{ text: "說過的話", draft: "" }]);
      everythingIsOff();
    }
  },

  async a_failure_before_the_start_is_an_error_with_a_code_and_a_message() {
    const starting = ai.captions();
    asked[0].allow();
    await until(() => sockets.length === 1);
    sockets[0].opens();
    sockets[0].says({ type: "ended", code: "not_open", message: "老師還沒開放這個功能，請問老師。" });
    const error = await starting.then(() => assert.fail("it started"), (e) => e);
    assert.ok(error instanceof page.Error);
    assert.deepEqual([error.code, error.message], ["not_open", "老師還沒開放這個功能，請問老師。"]);
  },
};

if (require.main === module) run(tests);
else module.exports = { BUSY, calls, click, clickWhilePreparing, end, GOES_ON, sounds, STOPS, useCode, useLocks };
