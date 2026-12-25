// 即時口譯 in stage/ai.js, for tests/test_ai_interpret_page.py: node interpret_page.js <ai.js> <test>
// The page and its fakes are in captions_page.js. Here it also has a fake speaker: the test says when a sound ended.
const assert = require("node:assert/strict");
const { ai, asked, everythingIsOff, isOpen, page, plain, run, settle, sockets, speak, until } = require("./captions_page.js");

const speakers = [];   // each AudioContext that played something
let now = 10;          // the clock of the speaker, in seconds
const Microphone = page.AudioContext;
page.AudioContext = class extends Microphone {
  constructor(options) { super(options); this.sounds = []; }
  get currentTime() { return now; }
  createBuffer(channels, length, rate) {
    return { channels, rate, duration: length / rate, copyToChannel(points) { this.points = [...points]; } };
  }
  createBufferSource() {
    if (!this.sounds.length) speakers.push(this);
    const sound = {
      connect: (to) => { assert.equal(to, this.destination); },
      start(at) { this.at = at; this.playing = true; },
      stop() { this.playing = false; },
      ends() { this.playing = false; this.onended(); },
    };
    this.sounds.push(sound);
    return sound;
  }
};
const playing = () => speakers.filter(({ state }) => state === "running").flatMap(({ sounds }) => sounds).filter((sound) => sound.playing);

const pcm = (...points) => new Int16Array(points).buffer;
const second = () => new Int16Array(24000).buffer;
const translates = (socket, sound) => socket.onmessage({ data: sound });
const STOPPED = { code: "stopped", message: "即時口譯停止了。" };
const microphoneIsOff = () => assert.equal(asked.at(-1).track.readyState, "ended");

/** ai.interpret() with a user who allows the microphone and a VCStage that starts. */
async function start(options = {}) {
  const shown = [];
  const starting = ai.interpret({ onText: (words) => shown.push(plain(words)), ...options });
  asked.at(-1).allow();
  const count = sockets.length;
  await until(() => sockets.length > count);
  const socket = sockets.at(-1);
  socket.opens();
  socket.says({ type: "started" });
  return { interpreting: await starting, socket, shown };
}
const stopWasSent = (socket) => until(() => socket.messages.at(-1).type === "stop");

const tests = {
  async the_page_gets_the_translated_text() {
    const { interpreting, socket, shown } = await start();
    assert.equal(socket.address, "ws://127.0.0.1:8790/api/ai/interpret");
    assert.equal(socket.binaryType, "arraybuffer");
    assert.deepEqual(socket.messages, [{ type: "start" }]);
    socket.says({ type: "words", text: "Welcome", original: "" });
    socket.says({ type: "words", text: "Welcome to Jiufen.", original: "" });
    assert.deepEqual(shown, [{ text: "Welcome", original: "" }, { text: "Welcome to Jiufen.", original: "" }]);
    assert.ok(await isOpen(interpreting.finished));
    assert.equal(asked[0].track.readyState, "live");
  },

  async it_works_without_onText() {
    const starting = ai.interpret();
    asked[0].allow();
    await until(() => sockets.length === 1);
    sockets[0].opens();
    assert.ok(await isOpen(starting));   // connected is not started
    sockets[0].says({ type: "started" });
    await starting;
    sockets[0].says({ type: "words", text: "Hi", original: "" });
  },

  async the_sound_plays_in_order_and_new_sound_and_text_arrive_while_it_plays() {
    const { socket, shown } = await start();
    translates(socket, pcm(0, 16384, -32768));
    translates(socket, second());
    socket.says({ type: "words", text: "Hello", original: "" });
    translates(socket, second());
    const [speaker] = speakers;
    assert.equal(speaker.sampleRate, 24000);
    const [first, next, last] = speaker.sounds;
    assert.deepEqual([first.buffer.channels, first.buffer.rate, first.buffer.points], [1, 24000, [0, 0.5, -1]]);
    assert.ok(first.at >= now);
    assert.equal(next.at, first.at + 3 / 24000);   // no gap, and not at the same time
    assert.equal(last.at, next.at + 1);
    assert.equal(playing().length, 3);
    assert.deepEqual(shown, [{ text: "Hello", original: "" }]);
    now += 60;   // all of it played, and then a new one came
    translates(socket, second());
    assert.ok(speaker.sounds[3].at >= now);
  },

  async the_first_stop_ends_the_microphone_and_the_last_translation_plays_to_its_end() {
    const { interpreting, socket, shown } = await start();
    translates(socket, second());
    interpreting.stop();
    await stopWasSent(socket);
    microphoneIsOff();
    assert.equal(playing().length, 1);
    translates(socket, second());
    socket.says({ type: "words", text: "Goodbye.", original: "" });
    socket.says({ type: "ended", ...STOPPED });
    socket.closes();
    assert.deepEqual(shown, [{ text: "Goodbye.", original: "" }]);
    const [first, last] = speakers[0].sounds;
    first.ends();
    assert.ok(await isOpen(interpreting.finished));
    assert.ok(last.playing);
    last.ends();
    assert.deepEqual(plain(await interpreting.finished), STOPPED);
    everythingIsOff();
    assert.equal(socket.messages.length, 2);   // one start and one stop
  },

  async without_a_translation_it_ends_when_vcstage_says_so() {
    const { interpreting, socket } = await start();
    ai.stopInterpreting();
    await stopWasSent(socket);
    assert.ok(await isOpen(interpreting.finished));
    socket.says({ type: "ended", ...STOPPED });
    assert.deepEqual(plain(await interpreting.finished), STOPPED);
    everythingIsOff();
  },

  async the_second_stop_is_silent_at_once() {
    for (const [stop, again] of [["stop", "stop"], ["ai", "ai"], ["stop", "ai"]]) {
      for (const ended of [false, true]) {   // did VCStage already give the last part?
        const { interpreting, socket } = await start();
        const press = (which) => { if (which === "ai") ai.stopInterpreting(); else interpreting.stop(); };
        translates(socket, second());
        translates(socket, second());
        press(stop);
        await stopWasSent(socket);
        if (ended) socket.says({ type: "ended", ...STOPPED });
        assert.equal(playing().length, 2);
        press(again);
        assert.equal(playing().length, 0);   // not a moment later
        assert.equal(socket.readyState, 3);
        translates(socket, second());        // it was on its way
        assert.equal(playing().length, 0);
        assert.deepEqual(plain(await interpreting.finished), STOPPED);
        everythingIsOff();
      }
    }
    ai.stopInterpreting();   // nothing to stop: no error
  },

  async a_stop_while_the_browser_asks_the_user() {
    const starting = ai.interpret();
    ai.stopInterpreting();
    const interpreting = await starting;
    assert.deepEqual(plain(await interpreting.finished), STOPPED);
    asked[0].allow();   // the user answers later
    await settle();
    everythingIsOff();
    assert.equal(sockets.length, 0);
  },

  async a_stop_while_it_connects() {
    for (const opened of [false, true]) {
      const starting = ai.interpret();
      asked.at(-1).allow();
      const count = sockets.length;
      await until(() => sockets.length > count);
      if (opened) sockets.at(-1).opens();
      ai.stopInterpreting();
      const interpreting = await starting;
      assert.deepEqual(plain(await interpreting.finished), STOPPED);
      assert.equal(sockets.at(-1).readyState, 3);   // so VCStage closes its connection to the router
      everythingIsOff();
    }
  },

  async when_it_ends_by_itself_the_microphone_ends_and_the_sound_plays_to_its_end() {
    for (const [end, code] of [[(socket) => socket.says({ type: "ended", code: "failed", message: "壞了。" }), "failed"],
                               [(socket) => socket.closes(), "network"]]) {
      const { interpreting, socket } = await start();
      translates(socket, second());
      end(socket);
      await until(() => asked.at(-1).track.readyState === "ended");
      assert.ok(await isOpen(interpreting.finished));
      const [sound] = playing();
      sound.ends();
      assert.equal((await interpreting.finished).code, code);
      everythingIsOff();
    }
  },

  async the_first_stop_of_the_user_never_ends_the_sound() {   // also when the microphone was off before the click
    const unplugged = async () => {
      asked.at(-1).track.onended();
      await stopWasSent(sockets.at(-1));
    };
    const ended = (socket) => socket.says({ type: "ended", code: "failed", message: "壞了。" });
    for (const [end, code] of [[unplugged, "microphone_lost"], [ended, "failed"]]) {
      const { interpreting, socket } = await start();
      translates(socket, second());
      await end(socket);
      interpreting.stop();
      await settle();
      assert.equal(playing().length, 1);
      assert.ok(await isOpen(interpreting.finished));
      assert.equal(socket.messages.filter(({ type }) => type === "stop").length, end === unplugged ? 1 : 0);
      interpreting.stop();
      assert.equal(playing().length, 0);
      assert.equal((await interpreting.finished).code, code);
      everythingIsOff();
    }
  },

  async the_page_knows_at_once_that_the_microphone_is_off_while_the_sound_still_plays() {
    const byItself = (socket) => socket.says({ type: "ended", code: "no_words", message: "3 分鐘。" });
    const stopped = (socket) => socket.closes();
    const byTheUser = () => ai.stopInterpreting();
    const unplugged = () => { const { track } = asked.at(-1); track.readyState = "ended"; track.onended(); };
    for (const end of [byItself, stopped, byTheUser, unplugged]) {
      const told = [];
      const onMicrophoneOff = (...given) => told.push([asked.at(-1).track.readyState, ...given]);
      const { interpreting, socket } = await start({ onMicrophoneOff });
      translates(socket, second());
      await settle();
      assert.deepEqual(told, []);   // it is on
      end(socket);
      await until(() => told.length);
      assert.equal(playing().length, 1);
      assert.ok(await isOpen(interpreting.finished));
      if (end === byTheUser || end === unplugged) {
        await stopWasSent(socket);
        socket.says({ type: "ended", ...STOPPED });
      }
      playing()[0].ends();
      await interpreting.finished;
      await settle();
      assert.deepEqual(told, [["ended"]]);   // one time, and the microphone was off
      everythingIsOff();
    }
  },

  async the_page_does_not_hear_of_the_microphone_after_the_end_or_before_the_start() {
    let told = 0;
    const onMicrophoneOff = () => { told += 1; };
    const { interpreting, socket } = await start({ onMicrophoneOff });
    socket.says({ type: "ended", code: "class_ended", message: "下課了。" });   // no sound is left
    await interpreting.finished;
    const before = told;
    await settle();
    assert.equal(told, before);
    told = 0;
    const starting = ai.interpret({ onMicrophoneOff });
    ai.stopInterpreting();
    await (await starting).finished;
    await settle();
    assert.equal(told, 0);
  },

  async an_error_in_onMicrophoneOff_does_not_keep_the_stop_from_vcstage() {
    const { interpreting, socket } = await start({ onMicrophoneOff: () => { throw new Error("the page is wrong"); } });
    process.once("unhandledRejection", () => {});
    interpreting.stop();
    await stopWasSent(socket);
    socket.says({ type: "ended", ...STOPPED });
    assert.deepEqual(plain(await interpreting.finished), STOPPED);
    everythingIsOff();
  },

  async the_first_sound_also_waits_a_moment() {   // the clock of a new speaker starts at 0
    now = 0;
    const { socket } = await start();
    translates(socket, second());
    assert.ok(speakers[0].sounds[0].at > 0);   // so a small delay of the next part makes no gap
  },

  async a_quiet_microphone_also_sends_its_sound() {
    const { socket } = await start();
    speak(4800, 0);
    await until(() => socket.sound.length === 2);
    assert.ok(socket.sound.every((part) => part.length === 2400 && part.every((point) => point === 0)));
  },

  async a_failure_before_the_start_is_an_error() {
    const starting = ai.interpret();
    asked[0].allow();
    await until(() => sockets.length === 1);
    sockets[0].opens();
    sockets[0].says({ type: "ended", code: "key_missing", message: "還沒有課堂金鑰。" });
    await assert.rejects(starting, { code: "key_missing", message: "還沒有課堂金鑰。" });
    everythingIsOff();
  },

  async after_the_end_it_can_start_again() {
    const first = await start();
    translates(first.socket, second());
    first.interpreting.stop();
    await stopWasSent(first.socket);
    first.socket.says({ type: "ended", ...STOPPED });
    await assert.rejects(ai.interpret(), { code: "busy" });   // its last sound still plays: the microphone would hear it
    playing()[0].ends();
    await first.interpreting.finished;
    await start();
  },
};

if (require.main === module) run(tests);
else module.exports = { playing, second, speakers, start, STOPPED, stopWasSent, translates };
