// 即時通話 in stage/ai.js, for tests/test_ai_call_page.py: node call_page.js <ai.js> <test>
// The page and its fakes are in captions_page.js. Here the browser can also play sound: the test moves its clock.
const assert = require("node:assert/strict");
const { ai, asked, contexts, everythingIsOff, isOpen, page, plain, run, settle, sockets, speak, start: startCaptions, until } =
  require("./captions_page.js");

const SHOPKEEPER = "你是點心店的店長。";
const STOPPED = { code: "stopped", message: "即時通話結束了。" };
const wanted = [];    // what the page asked of the browser for each microphone
const { getUserMedia } = page.navigator.mediaDevices;
page.navigator.mediaDevices.getUserMedia = (what) => {
  wanted.push(plain(what));
  return getUserMedia(what);
};

const played = [];    // each piece of sound that the page gave to the browser: { from, seconds, points, stopped }
let now = 0;          // the clock of the sound, in seconds
page.AudioContext = class extends page.AudioContext {
  get currentTime() { return now; }
  createBuffer(channels, length, rate) {
    assert.deepEqual([channels, rate], [1, 24000]);
    return { duration: length / rate, copyToChannel(points) { this.points = [...points]; } };
  }
  createBufferSource() {
    assert.equal(this.state, "running");
    const piece = { stopped: false };
    return {
      set buffer({ duration, points }) { Object.assign(piece, { seconds: duration, points }); },
      connect: (to) => { assert.equal(to, this.destination); },
      start(from) { piece.from = from; played.push(piece); },
      stop() { piece.stopped = true; },
    };
  }
};
/** What the user hears at this time. */
const playsNow = () => contexts.some(({ state }) => state === "running")
  && played.some(({ from, seconds, stopped }) => !stopped && from <= now && now < from + seconds);

/** ai.call() with a user who allows the microphone and a VCStage that connects. */
async function start(options = { instructions: SHOPKEEPER }) {
  const starting = ai.call(options);
  asked.at(-1).allow();
  const count = sockets.length;
  await until(() => sockets.length > count);
  const socket = sockets.at(-1);
  socket.opens();
  socket.says({ type: "started" });
  return { call: await starting, socket };
}
/** The AI says this many seconds. */
function says(socket, item, ...seconds) {
  socket.says({ type: "speaking", item });
  for (const one of seconds) socket.onmessage({ data: new Int16Array(one * 24000).fill(8192).buffer });
}

const tests = {
  async the_shell_gets_the_settings_and_the_sound() {
    const { call, socket } = await start({ instructions: SHOPKEEPER, greeting: false, voice: "cedar" });
    assert.equal(socket.address, "ws://127.0.0.1:8790/api/ai/call");
    assert.deepEqual(socket.messages, [{ type: "start", instructions: SHOPKEEPER, greeting: false, voice: "cedar" }]);
    speak(2400);
    await until(() => socket.sound.length === 1);
    assert.ok(await isOpen(call.finished));
  },

  async what_the_page_does_not_write_is_not_sent() {
    const { socket } = await start();
    assert.deepEqual(socket.messages, [{ type: "start", instructions: SHOPKEEPER }]);
    const without = ai.call();   // the shell says what is missing
    await assert.rejects(without, { code: "busy" });
  },

  async it_returns_only_when_it_is_connected() {
    const starting = ai.call({ instructions: SHOPKEEPER });
    asked[0].allow();
    await until(() => sockets.length === 1);
    sockets[0].opens();
    speak(4800);
    assert.ok(await isOpen(starting));
    assert.equal(sockets[0].sound.length, 0);
    sockets[0].says({ type: "started" });
    await starting;
  },

  async only_a_call_asks_for_the_removal_of_the_echo() {
    const { call, socket } = await start();
    socket.says({ type: "ended", ...STOPPED });
    await call.finished;
    await startCaptions();
    assert.deepEqual(wanted, [{ audio: { echoCancellation: true } }, { audio: true }]);
  },

  async the_sound_of_the_ai_plays_without_a_gap() {
    const { socket } = await start();
    now = 5;
    says(socket, "item_1", 0.5, 0.25);
    says(socket, "item_2", 1);
    const [first, second, third] = played;
    assert.ok(first.from >= 5 && first.from < 5.2);
    assert.equal(second.from, first.from + 0.5);
    assert.equal(third.from, second.from + 0.25);
    assert.ok(first.points.length === 12000 && first.points.every((point) => point === 0.25));
    now = 20;   // the AI was silent for a while
    says(socket, "item_3", 1);
    assert.ok(played[3].from >= 20 && played[3].from < 20.2);
  },

  async an_interruption_stops_the_sound_at_once_and_tells_how_much_was_played() {
    const { socket } = await start();
    says(socket, "item_1", 1, 1);
    says(socket, "item_2", 1);
    now = played[0].from + 1.25;
    assert.ok(playsNow());
    socket.says({ type: "interrupted" });
    assert.ok(!playsNow());
    assert.deepEqual(played.map(({ stopped }) => stopped).slice(1), [true, true]);
    assert.deepEqual(socket.messages.slice(1), [{ type: "heard", item: "item_1", ms: 1250 },
                                                { type: "heard", item: "item_2", ms: 0 }]);
    says(socket, "item_3", 1);   // the next answer plays at once, not after the sound that was thrown away
    now += 0.2;
    assert.ok(playsNow());
  },

  async an_interruption_after_a_pause_counts_only_the_sound() {   // the sound of the AI came too late for a moment
    const { socket } = await start();
    says(socket, "item_1", 1);
    now = 10;
    socket.onmessage({ data: new Int16Array(24000).buffer });
    now = played[1].from + 0.5;
    socket.says({ type: "interrupted" });
    assert.deepEqual(socket.messages.at(-1), { type: "heard", item: "item_1", ms: 1500 });
  },

  async nothing_is_told_when_nothing_plays() {
    const { socket } = await start();
    socket.says({ type: "interrupted" });
    says(socket, "item_1", 1);
    now = played[0].from + 1;   // the user heard all
    socket.says({ type: "interrupted" });
    assert.equal(socket.messages.length, 1);
  },

  async a_stop_turns_the_microphone_and_the_sound_off_at_once() {
    const { call, socket } = await start();
    says(socket, "item_1", 5);
    const stopping = call.stop();
    call.stop();
    ai.stopCall();
    everythingIsOff();   // it does not wait for the shell
    await until(() => socket.messages.length === 2);
    says(socket, "item_1", 1);   // it was on its way
    assert.equal(played.length, 1);
    speak(4800);
    assert.ok(await isOpen(call.finished));
    socket.says({ type: "ended", ...STOPPED });
    assert.deepEqual(plain(await call.finished), STOPPED);
    assert.deepEqual(plain(await stopping), STOPPED);
    assert.deepEqual(plain(await call.stop()), STOPPED);
    assert.deepEqual(socket.sent.slice(1), [{ type: "stop" }]);   // one stop, and no sound after it
  },

  async stop_call_works_while_it_connects() {
    ai.stopCall();   // nothing to stop: no error
    const asking = ai.call({ instructions: SHOPKEEPER });
    ai.stopCall();
    assert.deepEqual(plain(await (await asking).finished), STOPPED);
    asked[0].allow();   // the user answers later
    await settle();
    everythingIsOff();
    assert.equal(sockets.length, 0);

    const connecting = ai.call({ instructions: SHOPKEEPER });
    asked[1].allow();
    await until(() => sockets.length === 1);
    sockets[0].opens();
    ai.stopCall();
    assert.deepEqual(plain(await (await connecting).finished), STOPPED);
    assert.equal(sockets[0].readyState, 3);   // so VCStage closes its connection to the router
    everythingIsOff();
  },

  async a_failure_before_the_start_is_an_error() {
    const starting = ai.call();
    asked[0].allow();
    await until(() => sockets.length === 1);
    sockets[0].opens();
    assert.deepEqual(sockets[0].messages, [{ type: "start" }]);
    sockets[0].says({ type: "ended", code: "no_instructions", message: "還沒有寫 AI 是誰。" });
    await assert.rejects(starting, { code: "no_instructions", message: "還沒有寫 AI 是誰。" });
    everythingIsOff();
  },

  async the_end_of_the_connection_turns_everything_off() {
    const { call, socket } = await start();
    says(socket, "item_1", 5);
    socket.closes();   // VCStage stopped
    assert.equal((await call.finished).code, "network");
    everythingIsOff();
    const { call: second, socket: next } = await start();   // the user calls again
    next.says({ type: "ended", code: "failed", message: "出了問題。" });
    assert.deepEqual(plain(await second.finished), { code: "failed", message: "出了問題。" });
    everythingIsOff();
  },

  async a_lost_microphone_ends_the_call() {
    const { call, socket } = await start();
    asked[0].track.onended();
    await until(() => socket.messages.length === 2);
    socket.says({ type: "ended", ...STOPPED });
    const { code, message } = await call.finished;
    assert.equal(code, "microphone_lost");
    assert.ok(message.includes("即時通話"));
    everythingIsOff();
  },

  async the_page_knows_at_once_that_the_microphone_is_off() {
    const byTheCall = (call) => { call.stop(); call.stop(); };
    const byOtherCode = () => ai.stopCall();
    const unplugged = () => { const { track } = asked.at(-1); track.readyState = "ended"; track.onended(); };
    for (const end of [byTheCall, byOtherCode, unplugged]) {
      const told = [];
      const onMicrophoneOff = (...given) => told.push([asked.at(-1).track.readyState, ...given]);
      const { call, socket } = await start({ instructions: SHOPKEEPER, onMicrophoneOff });
      await settle();
      assert.deepEqual(told, []);   // it is on
      end(call);
      await settle();
      assert.deepEqual(told, [["ended"]]);
      assert.ok(await isOpen(call.finished));   // VCStage did not answer yet
      socket.says({ type: "ended", ...STOPPED });
      await call.finished;
      call.stop();
      await settle();
      assert.equal(told.length, 1);
    }
  },

  async the_stop_goes_out_before_the_page_hears_of_the_microphone() {   // so a page that waits then, as in alert(), keeps no call open
    const byTheUser = (call) => call.stop();
    const unplugged = () => asked.at(-1).track.onended();
    for (const end of [byTheUser, unplugged]) {
      let last;
      const { call, socket } = await start({ instructions: SHOPKEEPER, onMicrophoneOff: () => { last = socket.messages.at(-1); } });
      end(call);
      await settle();
      assert.deepEqual(last, { type: "stop" });
      socket.says({ type: "ended", ...STOPPED });
      await call.finished;
    }
  },

  async the_page_does_not_hear_of_the_microphone_before_the_start_or_after_the_end() {
    let told = 0;
    const options = { instructions: SHOPKEEPER, onMicrophoneOff: () => { told += 1; } };
    const starting = ai.call(options);
    ai.stopCall();
    await (await starting).finished;
    for (const end of [(socket) => socket.says({ type: "ended", code: "class_ended", message: "下課了。" }),
                       (socket) => socket.closes()]) {
      const { call, socket } = await start(options);
      end(socket);
      await call.finished;
      call.stop();
      await settle();
    }
    const { call, socket } = await start(options);
    call.stop();
    socket.says({ type: "ended", ...STOPPED });   // the end is already there
    await call.finished;
    await settle();
    assert.equal(told, 0);
  },

  async an_error_in_onMicrophoneOff_does_not_keep_the_stop_from_vcstage() {
    const { call, socket } = await start({ instructions: SHOPKEEPER, onMicrophoneOff: () => { throw new Error("the page is wrong"); } });
    const errors = [];
    process.once("unhandledRejection", (e) => errors.push(e.message));
    call.stop();
    await until(() => socket.messages.length === 2);
    assert.deepEqual(socket.messages.at(-1), { type: "stop" });
    socket.says({ type: "ended", ...STOPPED });
    assert.deepEqual(plain(await call.finished), STOPPED);
    await settle();
    assert.deepEqual(errors, ["the page is wrong"]);   // the console shows it
    everythingIsOff();
  },

  async a_browser_that_cannot_play_sound_has_a_text() {
    page.AudioContext = undefined;
    const error = await ai.call({ instructions: SHOPKEEPER }).then(() => assert.fail("it started"), (e) => e);
    assert.equal(error.code, "call_failed");
    assert.ok(error.message.includes("即時通話") && error.message.includes("Chrome"));
  },
};

if (require.main === module) run(tests);
else module.exports = { SHOPKEEPER, start, STOPPED };
