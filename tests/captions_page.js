// A page with stage/ai.js, for tests/test_ai_captions_page.py: node captions_page.js <ai.js> <test>
// The browser parts are fakes: the test is the user, the microphone and VCStage. The sound code of ai.js runs for real.
// captions_rules_page.js, call_page.js and interpret_page.js use the same page for their own tests.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");

const asked = [];      // each question for the microphone: { allow(), refuse() }
const clickListeners = [];
const sockets = [];
const contexts = [];
let nodes = [];
let soundThreadAnswers = true;

class Track { constructor() { this.readyState = "live"; } stop() { this.readyState = "ended"; } }

const getUserMedia = () => new Promise((resolve, reject) => {
  const track = new Track();
  asked.push({ track, allow: () => resolve({ getTracks: () => [track] }),
               refuse: (name = "NotAllowedError") => reject(new DOMException("no", name)) });
});

class WebSocket {
  static OPEN = 1;
  constructor(address) { Object.assign(this, { address, readyState: 0, sent: [] }); sockets.push(this); }
  send(data) {
    if (this.readyState === 0) throw new DOMException("still connecting", "InvalidStateError");
    if (this.readyState === 1) this.sent.push(typeof data === "string" ? JSON.parse(data) : new Int16Array(data));
  }
  close() { this.readyState = 3; }
  opens() { this.readyState = 1; this.onopen?.(); }
  says(message) { this.onmessage({ data: JSON.stringify(message) }); }
  closes() { this.readyState = 3; this.onclose(); }
  get sound() { return this.sent.filter((one) => one instanceof Int16Array); }
  get messages() { return this.sent.filter((one) => !(one instanceof Int16Array)); }
}

// The sound thread: it runs the code that ai.js gives to addModule. A message arrives later, as in a browser.
const blobs = new Map();
const processors = {};
class Port {
  postMessage(data) { setImmediate(() => this.other.onmessage?.({ data })); }
}
function pair() {
  const [a, b] = [new Port(), new Port()];
  a.other = b;
  b.other = a;
  return [a, b];
}
let nextPort = null;
const soundThread = vm.createContext({
  AudioWorkletProcessor: class { constructor() { this.port = nextPort; } },
  registerProcessor: (name, processor) => { processors[name] = processor; },
});

class AudioContext {
  constructor({ sampleRate }) {
    Object.assign(this, { sampleRate, state: "running", destination: {} });
    this.audioWorklet = { addModule: async (address) => { vm.runInContext(blobs.get(address), soundThread); } };
    contexts.push(this);
  }
  createMediaStreamSource() { return { connect: (node) => { node.hears = true; } }; }
  async close() { this.state = "closed"; }
}
class AudioWorkletNode {
  constructor(_context, name, options) {
    this.options = options;
    [this.port, nextPort] = pair();
    this.processor = new processors[name]();
    if (!soundThreadAnswers) this.processor.port.onmessage = null;
    nodes.push(this);
  }
  connect() {}
}
/** The microphone gives this many points, in the steps of a browser. */
function speak(count, value = 0.5) {
  for (const node of nodes.filter(({ hears }) => hears)) {
    for (let left = count; left > 0; left -= 128) {
      node.processor.process([[new Float32Array(Math.min(128, left)).fill(value)]]);
    }
  }
}

const page = vm.createContext({
  AbortController, setTimeout, clearTimeout, Error, console, WebSocket, AudioContext, AudioWorkletNode,
  Blob: class { constructor([text]) { this.text = text; } },
  URL: { createObjectURL: (blob) => { blobs.set("blob:1", blob.text); return "blob:1"; }, revokeObjectURL() {} },
  document: { scripts: [], addEventListener: (_type, listener) => clickListeners.push(listener) },
  location: { protocol: "http:", host: "127.0.0.1:8790" },
  window: { isSecureContext: true },
  navigator: { mediaDevices: { getUserMedia } },
});
vm.runInContext(fs.readFileSync(process.argv[2], "utf8") + "\nglobalThis.ai = ai;", page);
const ai = page.ai;

const settle = (ms = 10) => new Promise((resolve) => setTimeout(resolve, ms));
const plain = (value) => JSON.parse(JSON.stringify(value));   // an object of the page has another prototype
async function until(ready) {
  for (let i = 0; i < 300 && !ready(); i++) await settle();
  assert.ok(ready(), "it did not happen in 3 seconds");
}
async function isOpen(promise) {
  const open = Symbol();
  await settle();
  return await Promise.race([promise, Promise.resolve(open)]) === open;
}
function everythingIsOff() {
  assert.deepEqual(asked.map(({ track }) => track.readyState), asked.map(() => "ended"));
  assert.ok(contexts.every(({ state }) => state === "closed"));
}

/** ai.captions() with a user who allows the microphone and a VCStage that starts. */
async function start() {
  const shown = [];
  const starting = ai.captions({ onText: (words) => shown.push(plain(words)) });
  asked.at(-1).allow();
  const count = sockets.length;
  await until(() => sockets.length > count);
  const socket = sockets.at(-1);
  socket.opens();
  socket.says({ type: "started" });
  return { captions: await starting, socket, shown };
}
const STOPPED = { code: "stopped", message: "即時字幕停止了。" };

const tests = {
  async the_page_gets_the_words() {
    const { captions, socket, shown } = await start();
    assert.equal(socket.address, "ws://127.0.0.1:8790/api/ai/captions");
    assert.deepEqual(socket.messages, [{ type: "start" }]);
    socket.says({ type: "words", text: "", draft: "我要一晚" });
    socket.says({ type: "words", text: "我要一碗芋圓。", draft: "" });
    assert.deepEqual(shown, [{ text: "", draft: "我要一晚" }, { text: "我要一碗芋圓。", draft: "" }]);
    assert.ok(await isOpen(captions.finished));
    assert.equal(asked[0].track.readyState, "live");
  },

  async it_returns_only_after_the_start() {
    const starting = ai.captions();
    asked[0].allow();
    await until(() => sockets.length === 1);
    sockets[0].opens();
    assert.ok(await isOpen(starting));   // connected is not started
    speak(4800);
    assert.equal(sockets[0].sound.length, 0);
    sockets[0].says({ type: "started" });
    await starting;
    sockets[0].says({ type: "words", text: "沒有 onText 也可以", draft: "" });
  },

  async the_sound_is_pcm16_with_24_khz_and_one_channel() {
    const { socket } = await start();
    assert.equal(contexts[0].sampleRate, 24000);
    assert.deepEqual([nodes[0].options.channelCount, nodes[0].options.channelCountMode], [1, "explicit"]);
    speak(2400, 0.5);
    speak(2400, -2);   // too loud
    await until(() => socket.sound.length === 2);
    assert.deepEqual(socket.sound.map((part) => part.length), [2400, 2400]);
    assert.ok(socket.sound[0].every((point) => point === 16384));
    assert.ok(socket.sound[1].every((point) => point === -32767));
  },

  async a_stop_sends_the_rest_of_the_sound_and_waits_for_the_last_words() {
    const { captions, socket, shown } = await start();
    speak(2500);
    const stopping = captions.stop();
    captions.stop();
    ai.stopCaptions();
    await until(() => socket.messages.length === 2);
    assert.deepEqual(socket.sound.map((part) => part.length), [2400, 100]);
    assert.deepEqual(socket.sent.at(-1), { type: "stop" });
    everythingIsOff();   // before the last words
    assert.ok(await isOpen(captions.finished));
    socket.says({ type: "words", text: "再見！", draft: "" });
    socket.says({ type: "ended", ...STOPPED });
    socket.closes();
    assert.deepEqual(plain(await captions.finished), STOPPED);
    assert.deepEqual(plain(await stopping), STOPPED);
    assert.deepEqual(plain(await captions.stop()), STOPPED);
    assert.deepEqual(shown, [{ text: "再見！", draft: "" }]);
    assert.equal(socket.messages.length, 2);   // one stop
  },

  async a_stop_works_when_the_sound_thread_does_not_answer() {
    soundThreadAnswers = false;
    const { captions, socket } = await start();
    captions.stop();
    await until(() => socket.messages.length === 2);
    everythingIsOff();
  },

  async stop_captions_works_while_it_runs() {
    const { captions, socket } = await start();
    ai.stopCaptions();
    await until(() => socket.messages.length === 2);
    socket.says({ type: "ended", ...STOPPED });
    assert.equal((await captions.finished).code, "stopped");
    everythingIsOff();
    ai.stopCaptions();   // nothing to stop: no error
  },

  async a_stop_while_the_browser_asks_the_user() {
    const starting = ai.captions();
    ai.stopCaptions();
    const captions = await starting;
    assert.deepEqual(plain(await captions.finished), STOPPED);
    asked[0].allow();   // the user answers later
    await settle();
    everythingIsOff();
    assert.equal(sockets.length, 0);
  },

  async a_stop_while_it_connects() {
    for (const opened of [false, true]) {
      const starting = ai.captions();
      asked.at(-1).allow();
      const count = sockets.length;
      await until(() => sockets.length > count);
      if (opened) sockets.at(-1).opens();
      ai.stopCaptions();
      const captions = await starting;
      assert.deepEqual(plain(await captions.finished), STOPPED);
      assert.deepEqual(plain(await captions.stop()), STOPPED);
      assert.equal(sockets.at(-1).readyState, 3);   // so VCStage closes its connection to the router
      everythingIsOff();
    }
  },

  async after_a_stop_it_can_start_again() {
    const first = await start();
    first.captions.stop();
    await until(() => first.socket.messages.length === 2);
    first.socket.says({ type: "ended", ...STOPPED });
    await first.captions.finished;
    const second = await start();
    second.socket.says({ type: "words", text: "", draft: "又開始了" });
    assert.deepEqual([first.shown, second.shown], [[], [{ text: "", draft: "又開始了" }]]);
  },

  async a_failure_before_the_start_is_an_error() {
    const starting = ai.captions();
    asked[0].allow();
    await until(() => sockets.length === 1);
    sockets[0].opens();
    sockets[0].says({ type: "ended", code: "key_missing", message: "還沒有課堂金鑰。" });
    await assert.rejects(starting, { code: "key_missing", message: "還沒有課堂金鑰。" });
    everythingIsOff();
  },

  async without_the_permission_it_is_an_error() {
    const starting = ai.captions();
    asked[0].refuse();
    await assert.rejects(starting, { code: "microphone_blocked" });
    assert.equal(sockets.length, 0);
  },

  async a_failure_after_the_start_is_in_finished() {
    const { captions, socket } = await start();
    socket.says({ type: "ended", code: "network", message: "斷線了。" });
    assert.deepEqual(plain(await captions.finished), { code: "network", message: "斷線了。" });
    everythingIsOff();
  },

  async when_vcstage_stops_the_words_stay() {
    const { captions, socket, shown } = await start();
    socket.says({ type: "words", text: "第一句。", draft: "第二" });
    socket.closes();
    assert.equal((await captions.finished).code, "network");
    assert.deepEqual(shown.at(-1), { text: "第一句。第二", draft: "" });
    everythingIsOff();
  },
};

function run(list) {
  let done = false;   // process.exit() below: a test can leave a timer of ai.js open
  process.on("exit", (code) => { if (!done && code === 0) process.exitCode = 1; });   // a promise that never settles
  list[process.argv[3]]().then(() => { done = true; process.exit(); }, (e) => { console.error(e); process.exit(1); });
}
if (require.main === module) run(tests);
else module.exports = { ai, asked, clickListeners, contexts, everythingIsOff, isOpen, page, plain, run, settle, sockets, speak, start, until,
  STOPPED };
