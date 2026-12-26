// A page with stage/ai.js, for tests/test_ai_speak_stop.py: node speech_page.js <ai.js> <test>
// The browser parts are fakes: fetch waits until the test answers, and Audio plays until the test ends it.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");

const calls = [];    // each fetch: { signal, answer(), refuse() }
const sounds = [];   // each Audio
let playWaits = false;
const clickListeners = [];

function fetch(_path, { signal }) {
  return new Promise((resolve, reject) => {
    const abort = () => reject(new DOMException("aborted", "AbortError"));
    if (signal?.aborted) return abort();
    signal?.addEventListener("abort", abort);
    calls.push({
      signal,
      answer: () => resolve({ ok: true, blob: async () => ({}) }),
      refuse: () => resolve({ ok: false, status: 409, json: async () => ({ error: "上一個還沒做完，請等一下。", code: "busy" }) }),
    });
  });
}

class Audio {
  constructor() { this.playing = false; this.started = false; sounds.push(this); }
  play() {
    return new Promise((resolve, reject) => {
      this.start = () => { this.playing = this.started = true; resolve(); };
      this.interrupt = () => reject(new DOMException("interrupted by pause()", "AbortError"));
      if (!playWaits) this.start();
    });
  }
  pause() { this.playing = false; if (!this.started) this.interrupt(); }
}

// Between two listeners of one click, a browser runs only the code after an await, and no timer.
async function goOn() { for (let i = 0; i < 50; i++) await null; }

class Button {
  constructor(id, textContent, label = null) { Object.assign(this, { id, textContent, label, disabled: false }); }
  closest() { return this; }
  getAttribute(name) { return name === "aria-label" ? this.label : null; }
  async click() {   // as in Chrome: window.event is still there for the code that goes on after an await
    if (this.disabled) return;
    const event = page.window.event = { target: this };
    clickListeners.forEach((listener) => listener(event));
    await goOn();
    this.onclick?.();
    await goOn();
    page.window.event = undefined;
  }
}

const speakButton = new Button("speakButton", "念出介紹（AI 語音）");
const stopButton = new Button("stopButton", "停止");
const message = { textContent: "" };
const intro = { textContent: "歡迎來到九份" };
const source = fs.readFileSync(process.argv[2], "utf8").replaceAll("\r\n", "\n");
const page = vm.createContext({
  fetch, Audio, AbortController, setTimeout, clearTimeout, Error, console,
  URL: { createObjectURL: () => "blob:1", revokeObjectURL() {} },
  document: { scripts: [{ textContent: "" }], addEventListener: (type, listener) => { if (type === "click") clickListeners.push(listener); } },
  window: { isSecureContext: true },
  navigator: { mediaDevices: { getUserMedia: () => new Promise(() => {}) } },   // the user does not answer
  speakButton, stopButton, message, intro,
});
vm.runInContext(source + "\nglobalThis.ai = ai;", page);
const ai = page.ai;

const settle = (ms = 20) => new Promise((resolve) => setTimeout(resolve, ms));
async function until(ready) {
  for (let i = 0; i < 200 && !ready(); i++) await settle();
  assert.ok(ready(), "it did not happen in 4 seconds");
}

// The example at the top of ai.js, as the student copies it.
function useExample() {
  const example = source.split("// 朗讀：")[1].split("// 例子：\n")[1].split("//\n// 語音輸入：")[0];
  vm.runInContext(example.replace(/^\/\/ {0,3}/gm, ""), page);
}

// The example before VC-484. Pages of students have it, and 更新 VCStage does not change them.
function useOldExample() {
  vm.runInContext(`
    let sound = null;
    stopButton.onclick = () => sound?.stop();
    speakButton.onclick = async () => {
      sound?.stop();
      speakButton.disabled = true;
      speakButton.textContent = "處理中…";
      message.textContent = "";
      try {
        sound = await ai.speak(intro.textContent);
      } catch (e) {
        message.textContent = e.message;
      } finally {
        speakButton.textContent = "念出介紹（AI 語音）";
        speakButton.disabled = false;
      }
    };`, page);
}

async function stopWhilePreparing() {
  await speakButton.click();
  await until(() => calls.length === 1);
  assert.equal(speakButton.textContent, "處理中…");
  await stopButton.click();
  await settle();
  assert.equal(calls[0].signal.aborted, true);
  calls[0].answer();
  await settle();
  assert.equal(sounds.length, 0);
  assert.deepEqual([speakButton.disabled, speakButton.textContent, message.textContent], [false, "念出介紹（AI 語音）", ""]);
  await speakButton.click();   // and again: it works
  await until(() => calls.length === 2);
  calls[1].answer();
  await until(() => sounds[0]?.playing);
}

async function stopWhilePlaying() {
  await speakButton.click();
  await until(() => calls.length === 1);
  calls[0].answer();
  await until(() => sounds[0]?.playing);
  await settle();
  await stopButton.click();
  assert.equal(sounds[0].playing, false);
}

const tests = {
  async example_preparing() { useExample(); await stopWhilePreparing(); },
  async example_playing() { useExample(); await stopWhilePlaying(); },
  async old_example_preparing() { useOldExample(); await stopWhilePreparing(); },
  async old_example_playing() { useOldExample(); await stopWhilePlaying(); },

  async old_example_second_time() {
    useOldExample();
    await stopWhilePlaying();
    await speakButton.click();
    await until(() => calls.length === 2);
    await stopButton.click();
    await settle();
    assert.equal(calls[1].signal.aborted, true);
    assert.equal(speakButton.disabled, false);
  },

  // sound.stop() is in the description of ai.speak since the first version. A page that uses it works without a change.
  async sound_stop_while_it_plays() {   // the label says nothing, so only sound.stop() stops it
    const quiet = new Button("quiet", "■");
    for (const count of [1, 2]) {   // and again after a stop
      const speaking = ai.speak("歡迎來到九份");
      await until(() => calls.length === count);
      calls[count - 1].answer();
      const sound = await speaking;
      quiet.onclick = () => sound.stop();
      assert.equal(sounds[count - 1].playing, true);
      await quiet.click();
      assert.equal(sounds[count - 1].playing, false);
      await sound.finished;
      await quiet.click();   // a second stop is no error
    }
  },

  async sound_stop_stops_only_that_sound() {
    const first = ai.speak("第一個");
    await until(() => calls.length === 1);
    calls[0].answer();
    const sound = await first;
    const second = ai.speak("第二個");
    await until(() => calls.length === 2);
    calls[1].answer();
    await second;
    sound.stop();
    assert.deepEqual(sounds.map(({ playing }) => playing), [false, true]);
  },

  async another_label_or_id() {
    for (const button of [new Button("quiet", "■ 停止"), new Button("quiet", "停止朗讀"), new Button("quiet", "停止念介紹"),
                          new Button("quiet", "■", "停止"),
                          new Button("stopButton", "■")]) {
      const speaking = ai.speak("歡迎");
      await until(() => calls.at(-1) && !calls.at(-1).signal.aborted);
      await button.click();
      await (await speaking).finished;
    }
    assert.equal(sounds.length, 0);
  },

  async another_button_does_not_stop() {
    const speaking = ai.speak("歡迎");
    await until(() => calls.length === 1);
    await new Button("likeButton", "喜歡").click();
    await new Button("timer", "停止計時").click();
    await new Button("talk", "停止語音輸入").click();
    calls[0].answer();
    await speaking;
    assert.equal(sounds[0].playing, true);
    await new Button("other", "停止").click();   // the page itself stops a sound that plays
    assert.equal(sounds[0].playing, true);
  },

  async the_stop_button_of_a_recording_does_not_stop() {
    const speaking = ai.speak("歡迎");
    await until(() => calls.length === 1);
    ai.listen();
    await new Button("talkButton", "停止").click();
    calls[0].answer();
    await speaking;
    assert.equal(sounds[0].playing, true);
  },

  async the_button_that_started_it_does_not_stop() {   // a page with one button: its onclick would start a new one
    const both = new Button("both", "朗讀／停止");
    let speaking;
    both.onclick = () => { speaking ??= ai.speak("歡迎"); };
    await both.click();
    await until(() => calls.length === 1);
    await both.click();
    calls[0].answer();
    await speaking;
    assert.equal(sounds[0].playing, true);
  },

  async a_stop_button_that_also_starts_a_new_one() {   // the new one waits until VCStage saw that the old one left
    const again = new Button("again", "停止／重念");
    const all = [ai.speak("歡迎")];
    again.onclick = () => { all.push(ai.speak("歡迎")); };
    for (const count of [1, 2]) {   // the second click stops what the first click started
      await until(() => calls.length === count);
      const clicked = Date.now();
      await again.click();
      await until(() => calls.length === count + 1);
      assert.equal(calls[count - 1].signal.aborted, true);
      assert.ok(Date.now() - clicked >= 250);
    }
    calls[2].answer();
    await Promise.all(all);
    assert.deepEqual(sounds.map(({ playing }) => playing), [true]);
  },

  async an_old_page_goes_on_before_its_own_onclick() {   // so the text of its onclick is the last one
    speakButton.onclick = async () => {
      await ai.speak("歡迎");
      message.textContent = "正在念";
    };
    stopButton.onclick = () => { message.textContent = "已停止"; };
    await speakButton.click();
    await until(() => calls.length === 1);
    await stopButton.click();
    await settle();
    assert.equal(calls[0].signal.aborted, true);
    assert.equal(message.textContent, "已停止");
  },

  async stop_the_second_part_also() {   // a page that reads parts, and goes on after a stop
    const parts = (async () => { await ai.speak("第一段"); await ai.speak("第二段"); })();
    for (const count of [1, 2]) {
      await until(() => calls.length === count);
      await stopButton.click();
    }
    await parts;
    assert.equal(sounds.length, 0);
  },

  async stop_the_second_part_after_the_first_one_played() {
    let sound = null;
    stopButton.onclick = () => sound?.stop();
    const parts = (async () => {
      for (const text of ["第一段", "第二段"]) {
        sound = await ai.speak(text);
        await sound.finished;
      }
    })();
    await until(() => calls.length === 1);
    calls[0].answer();
    await until(() => sounds[0]?.playing);
    await settle();
    await stopButton.click();
    await until(() => calls.length === 2);
    await stopButton.click();
    await parts;
    assert.equal(sounds.length, 1);
  },

  async stop_before_the_browser_plays() {
    playWaits = true;
    const speaking = ai.speak("歡迎");
    await until(() => calls.length === 1);
    calls[0].answer();
    await until(() => sounds[0]?.start);
    ai.stopSpeaking();
    await (await speaking).finished;
    assert.equal(sounds[0].playing, false);
  },

  async a_new_one_directly_after_the_stop() {
    const first = ai.speak("第一個");
    await until(() => calls.length === 1);
    ai.stopSpeaking();
    const stopped = Date.now();
    const second = ai.speak("第二個");
    await until(() => calls.length === 2);
    assert.ok(Date.now() - stopped >= 250);   // VCStage needs this time to see that the first one left
    calls[1].answer();
    await Promise.all([first, second]);
    assert.equal(sounds.length, 1);
    assert.equal(sounds[0].playing, true);
  },

  async a_failure_is_still_an_error() {
    const speaking = ai.speak("歡迎");
    await until(() => calls.length === 1);
    calls[0].refuse();
    await assert.rejects(speaking, { code: "busy", message: "上一個還沒做完，請等一下。" });
    ai.stopSpeaking();   // nothing to stop: no error
  },
};

let done = false;
process.on("exit", (code) => { if (!done && code === 0) process.exitCode = 1; });   // a promise that never settles
tests[process.argv[3]]().then(() => { done = true; }, (e) => { console.error(e); process.exit(1); });
