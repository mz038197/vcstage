// ai.js：網頁朗讀、語音輸入、即時字幕和決策的唯一入口。
// 它把內容送到殼層的 /api/ai/ 下面，每一種功能有自己的網址。課堂金鑰由殼層處理，網頁裡沒有金鑰。
// 規則都在殼層：共用的在 shell/ai.py 和 shell/ai_live.py（即時的功能），每一種功能的在 shell/ai_speak.py、
// shell/ai_listen.py、shell/ai_captions.py 和 shell/ai_decide.py。
// 要改這個檔案，也要一起看那裡。
//
// 失敗時都丟出 Error：message 是可以直接給使用者看的中文說明，code 給程式判斷（例如 "busy"）。
// 即時字幕開始以後才失敗時，不丟出 Error，原因在 finished。
//
// 每一種功能的規則：
//   - 只在使用者按了以後才呼叫。不可以在打開網頁時或用計時器自動呼叫，因為會用掉額度。
//   - 同一種一次一個。上一個還沒做完時，code 是 "busy"。
//   - 等待時讓開始的按鈕不能按，按鈕上顯示「處理中…」。最多等 60 秒，超過時 code 是 "time_limit"。
//     即時字幕的等待不一樣，寫在它自己的部分。
//   - 失敗時不可以自動再試。顯示 message，讓使用者自己決定。
//   - 只有開這個專案的電腦可以用。別台電腦的 code 是 "not_this_computer"，網頁的其他部分要照常能用。
//
// 決策：對一段文字問一個問題，拿到固定形式的答案和把握。規則在 shell/ai_decide.py。
//   const { answer, confidence } = await ai.yesNo(留言, "這是在問問題嗎？");               // answer 是 true 或 false
//   const { answer, confidence } = await ai.choose(留言, "這是哪一種留言？", ["問題", "稱讚", "抱怨"]);
//   const { answer, confidence } = await ai.score(留言, "有多急？", ["不急", "有點急", "很急"]);   // 從最低排到最高
//   - choose 和 score 的 answer 是你寫的其中一個文字。
//   - confidence 是把握，從 0 到 1。太低時（例如小於 0.6），網頁要顯示「不確定」。
//   - 文字最多 4000 字。問題加上全部選項也最多 4000 字。
//   - 選項 2 到 255 個，等級 2 到 10 個，不可以空白或重複。
//   - AI 會判斷錯。結果只可以存進使用者剛新增的那一筆，不可以照結果自動刪除、隱藏或改其他資料。
//
// 朗讀：
//   const sound = await ai.speak("歡迎來到九份");   // 聲音開始播就回來。準備聲音時被停止，也會回來
//   ai.stopSpeaking();                              // 停止朗讀。準備聲音時和播的時候都可以用
//   sound.stop();                                   // 只停止這一個
//   await sound.finished;                           // 等它播完，或等它被停止
//   await ai.speak("歡迎光臨！", { voice: "Puck", tone: "像海盜一樣大聲又開心" });   // 選聲音和語氣，都可以不寫
//   - 文字最多 1000 字。語氣用一句話描述。
//   - 可以用的聲音寫在 shell/ai_speak.py。名字不對時，message 會列出可以用的名字。
//   - 網頁要寫明這是 AI 的聲音。
//   - 播新的以前，先用 ai.stopSpeaking() 停止舊的，不然兩個聲音會一起播。
//   - 準備聲音時被停止，不算失敗：ai.speak 不丟出 Error，聲音不會播，finished 已經完成。
//   - 「停止」按鈕在等待時也要能按。
//   - 一段接一段念時，網頁要自己記住使用者按了停止，不要再念下一段。
//
// 例子：
//   stopButton.onclick = () => ai.stopSpeaking();
//   speakButton.onclick = async () => {
//     ai.stopSpeaking();
//     speakButton.disabled = true;
//     speakButton.textContent = "處理中…";
//     message.textContent = "";
//     try {
//       await ai.speak(intro.textContent);
//     } catch (e) {
//       message.textContent = e.message;
//     } finally {
//       speakButton.textContent = "念出介紹（AI 語音）";
//       speakButton.disabled = false;
//     }
//   };
//
// 語音輸入：
//   const recording = await ai.listen();    // 麥克風打開，開始錄音就回來
//   const text = await recording.stop();    // 停止錄音，等文字
//   await recording.finished;               // 等錄音停止：stop()、到 60 秒自動停，或錄音中斷
//   - 到 60 秒自動停，並且馬上轉成文字。之後呼叫 stop() 仍然拿得到文字。
//   - stop() 可以呼叫很多次，都是同一個結果。錄音停止後，麥克風就關掉。
//   - 網頁要寫明「錄音會送到 AI 服務」。錄音時顯示「正在錄音」，finished 以後就不要再顯示。
//   - 即時字幕進行中不能用，code 是 "busy"。
//   - 沒有權限時 code 是 "microphone_blocked"，沒有麥克風時是 "no_microphone"，沒有聽到聲音時是 "no_sound"。
//
// 例子（同一個按鈕開始和停止）：
//   let recording = null;
//   talkButton.onclick = async () => {
//     if (recording) { recording.stop(); return; }   // 下面的 stop() 拿文字和錯誤
//     talkButton.disabled = true;
//     try {
//       recording = await ai.listen();
//       message.textContent = "正在錄音，再按一次就停止";
//       talkButton.textContent = "停止";
//       talkButton.disabled = false;
//       await recording.finished;
//       talkButton.disabled = true;
//       talkButton.textContent = "處理中…";
//       message.textContent = "";
//       input.value = await recording.stop();
//     } catch (e) {
//       message.textContent = e.message;
//     } finally {
//       recording = null;
//       talkButton.textContent = "用說的";
//       talkButton.disabled = false;
//     }
//   };
//
// 即時字幕：一邊說，字一邊出現在網頁上。規則在 shell/ai_captions.py。
//   const captions = await ai.captions({ onText });   // 開始聽就回來
//   ai.stopCaptions();                      // 停止。開始以前的等待和進行中都可以用。沒有即時字幕時也可以呼叫
//   captions.stop();                        // 一樣是停止，可以呼叫很多次
//   const { code, message } = await captions.finished;   // 等它結束。message 是結束的原因，可以直接顯示
//   await ai.captions({ onText, languages: ["ja", "en"], keywords: ["九份", "芋圓"] });   // 換語言，先給難聽懂的字
//   - 字每次有變化，就呼叫 onText({ text, draft })。text 是已經定下來的全部文字，draft 是後面還可能改的部分。
//     兩個都是全部，所以直接換掉畫面上的字，不要接在後面。兩個要看得出不同。
//   - languages：不寫時是 ["zh-tw", "en"]，也就是台灣中文，可以夾雜英文。用小寫的代碼，1 到 10 個。
//     有 "zh-tw"，而且沒有日文或其他中文時，字會轉成台灣繁體，少數字可能轉錯。
//   - keywords：人名、地名和其他難聽懂的字。最多 100 個，每一個最多 50 字，不可以空白、換行，或有 < 和 >。
//     繁體的名字照你寫的顯示，例如寫了「余先生」，就不會被轉成「餘先生」。一個字的不算。
//   - 使用者按停止後，最後一句也會變成字，最多等 8 秒。
//   - 會自己停：一次最多 15 分鐘（code 是 "time_limit_reached"），或連續 3 分鐘沒有新的字（"no_words"）。
//     這時草稿馬上定下來，最後一刻說的話可能沒有字。網頁不可以自己再開始，要由使用者再按一次。
//   - 斷線或出錯時也會停，不會自動重連。已經出現的字會留著。關掉或重新整理網頁時，馬上停。
//   - 網頁要在按鈕旁邊寫明「聲音會送到 AI 服務轉成字幕」，按以前就看得到。進行中顯示「正在聽」，finished 以後就不要再顯示。
//   - 「停止」按鈕永遠可以按，等待時也一樣。等待時被停止，不算失敗：ai.captions 不丟出 Error，finished 的 code 是 "stopped"。
//   - 一次一個，也不能和語音輸入同時用：第二個的 code 是 "busy"。可以同時朗讀，但是喇叭的聲音可能變成字幕。
//   - 網頁本來就有朗讀時，它的停止按鈕要用 ai.stopSpeaking()。舊的網頁只有 sound?.stop()，加了即時字幕以後，
//     它在準備聲音時就停不下來，所以要一起改。
//   - VCStage 不存聲音和文字。
//
//   結束的 code（在 finished）：
//     "stopped"             使用者停止了
//     "time_limit_reached"  到 15 分鐘
//     "no_words"            3 分鐘沒有新的字
//     "microphone_lost"     麥克風中途斷了。開始以前就斷時，是丟出 Error
//     其他                   斷線或出錯，例如 "network" 和 "failed"
//   不能開始的 code（丟出 Error）：
//     "microphone_blocked"、"no_microphone"、"microphone_failed"   沒有權限、沒有麥克風、麥克風打不開
//     "busy"                上一個還沒做完，或正在用語音輸入
//     "not_open"            老師還沒開放即時字幕，要問老師
//     "class_not_started"   課堂還沒開始
//     "key_missing"、"key_rejected"   沒有課堂金鑰，或金鑰不對、過期
//     "wrong_languages"、"wrong_keywords"   languages 或 keywords 的格式不對，message 會說怎麼寫
//     "time_limit"          15 秒還不能開始
//     "failed"              AI 服務不能用。也可能是它不認識 languages 裡的代碼
//     "captions_failed"     這個瀏覽器不能用
//     另外有 "network"、"too_many" 和 "not_this_computer"
//
// 例子（即時字幕）：
//   <button id="captionButton">開始字幕</button>
//   <button id="stopCaptionButton">停止字幕</button>
//   <small>聲音會送到 AI 服務轉成字幕。</small>
//   <p id="captionStatus" role="status"></p>
//   <p style="white-space: pre-wrap"><span id="captionText"></span><span id="captionDraft" style="opacity: 0.6; text-decoration: underline dotted"></span></p>
//   <script src="ai.js"></script>
//   <script>
//     stopCaptionButton.onclick = () => {
//       if (captionButton.disabled) captionStatus.textContent = "正在停止…";
//       ai.stopCaptions();
//     };
//     captionButton.onclick = async () => {
//       captionButton.disabled = true;
//       captionStatus.textContent = "準備中…";
//       const before = captionText.textContent && captionText.textContent + "\n";   // 上一次的字留著
//       try {
//         const captions = await ai.captions({
//           onText: ({ text, draft }) => {
//             captionText.textContent = before + text;
//             captionDraft.textContent = draft;
//           },
//         });
//         captionStatus.textContent = "正在聽";
//         const end = await captions.finished;
//         captionStatus.textContent = end.message;   // 結束的原因
//       } catch (e) {
//         captionStatus.textContent = e.message;
//       } finally {
//         captionButton.disabled = false;
//       }
//     };
//   </script>

const ai = (() => {
  const fail = (message, code) => Object.assign(new Error(message), { code });
  const NO_SHELL = "連不到本機程式，請確認終端機裡的程式還在執行。";   // VCStage does not run, or it stopped during the call

  // 送到殼層。成功時回傳 Response，失敗時丟出有 code 的 Error。
  async function send(path, type, body, signal) {
    let response;
    try {
      response = await fetch(path, { method: "POST", headers: { "Content-Type": type }, body, signal });
    } catch {
      throw fail(NO_SHELL, "network");
    }
    if (!response.ok) {   // the shell's Chinese text is in error
      const result = await response.json().catch(() => ({}));
      throw fail(result.error || `沒有成功（HTTP ${response.status}）。`, result.code || "failed");
    }
    return response;
  }

  const sendJson = (path, values, signal) => send(path, "application/json", JSON.stringify(values), signal);

  async function decide(kind, text, question, names = {}) {
    const response = await sendJson("/api/ai/decide",
      { text: String(text ?? ""), kind, question: String(question ?? ""), ...names });
    return response.json().catch(() => {
      throw fail("答案沒有傳完，請再試一次。", "network");
    });
  }

  const texts = (list) => Array.isArray(list) ? list.map(String) : list;   // the shell refuses what is no list

  const yesNo = (text, question) => decide("yes_no", text, question);
  const choose = (text, question, options) => decide("choose", text, question, { options: texts(options) });
  const score = (text, question, levels) => decide("score", text, question, { levels: texts(levels) });

  const buttonOf = (event) => event?.target?.closest?.("button") ?? null;

  const LEAVE_TIME = 300;            // ms. The shell looks each 0.1 s if the page left. Until then, the next one is "busy"
  const speaking = new Set();        // each 朗讀 that prepares its sound or plays: { preparing, startedBy, stop() }
  let shellIsFree = Promise.resolve();
  let stopEvent = null;              // the event of the newest stop. A page can start the next part in the same event

  async function speak(text, { voice, tone } = {}) {
    const stopped = new AbortController();
    let audio = null;
    let end;
    const finished = new Promise((resolve) => { end = resolve; });
    const stop = () => {
      if (speaking.has(current)) stopEvent = window.event;
      if (current.preparing && !stopped.signal.aborted) {
        shellIsFree = new Promise((resolve) => { setTimeout(resolve, LEAVE_TIME); });
      }
      stopped.abort();   // it also ends the call to the shell
      audio?.pause();
      end();
    };
    const current = { preparing: true, startedBy: window.event === stopEvent ? null : buttonOf(window.event), stop };
    speaking.add(current);
    finished.then(() => speaking.delete(current));
    try {
      await shellIsFree;
      const response = await sendJson("/api/ai/speak", { text: String(text ?? ""), voice, tone }, stopped.signal);
      const blob = await response.blob().catch(() => {
        throw fail("聲音沒有傳完，請再試一次。", "network");
      });
      if (!stopped.signal.aborted) {
        audio = new Audio(URL.createObjectURL(blob));
        audio.onended = audio.onerror = () => end();
        finished.then(() => URL.revokeObjectURL(audio.src));
        await start(audio);
      }
    } catch (e) {
      end();
      if (!stopped.signal.aborted) throw e;   // a stop is not a failure
    } finally {
      current.preparing = false;
    }
    return { finished, stop };
  }

  async function start(audio) {
    try {
      await audio.play();   // it returns when the sound starts
    } catch (e) {
      throw e.name === "NotAllowedError"
        ? fail("瀏覽器還不讓這個網頁發出聲音。請在網頁上按一下，再試一次。", "sound_blocked")
        : fail("瀏覽器播不出這個聲音，請再試一次。", "failed");
    }
  }

  const stopSpeaking = () => speaking.forEach(({ stop }) => stop());

  // Pages from before ai.stopSpeaking() have only sound.stop(), and no sound yet while it is prepared. 更新 VCStage does
  // not change these pages. So a click on their stop button stops here: the id of the old example, or a label such as
  // 「停止」 or 「停止朗讀」. The label 「停止計時」 is for something else. The button that started the 朗讀 does not count:
  // its onclick can start a new one. It does count when the same click stopped a 朗讀 first.
  // 「停止」 can also be the button of a 即時字幕, and that one stops no 朗讀. So this is only for a page without 即時字幕.
  const STOP_LABEL = /停止(朗讀|播放|聲音|語音(?!輸入)|念|唸|介紹|(?!\p{L}))/u;
  document.addEventListener("click", (event) => {
    const button = buttonOf(event);
    if (!button || listening || pageHasCaptions()) return;   // 「停止」 can also be the button of a 語音輸入
    if (button.id === "stopButton" || STOP_LABEL.test(`${button.textContent} ${button.getAttribute("aria-label") ?? ""}`)) {
      speaking.forEach(({ preparing, startedBy, stop }) => {
        if (preparing && startedBy !== button) stop();
      });
    }
  }, true);   // before the page's own onclick, which can start a new one

  // The code in the page tells it before the first use. For code in a file of its own, only the first use tells it.
  const pageHasCaptions = () => captionsUsed
    || [...document.scripts].some(({ textContent }) => /\bai\s*\.\s*(captions|stopCaptions)\b/.test(textContent));

  const RECORDING_LIMIT = 60000;   // ms
  let listening = false;           // from ai.listen() until its text or its error
  let captionsUsed = false;        // the page called ai.captions() or ai.stopCaptions()
  const captioning = new Set();    // each 即時字幕 from ai.captions() until its end: { stop() }. At most one
  const interpreting = new Set();  // the same for 即時口譯, until its last sound played

  // These functions do not use the microphone together. In this page, listening, captioning and interpreting say who has it. The
  // shell does not know of a recording before it ends, so this lock of the browser is for the other tabs of VCStage.
  // The browser frees it when the page goes away. It returns the function that frees it.
  const MICROPHONE_WAIT = 1000;    // ms. The one before can be at its end

  function refuseWhenMicrophoneIsUsed() {
    if (listening || captioning.size || interpreting.size) throw fail("上一個還沒做完，請等一下。", "busy");
  }

  function takeMicrophone() {
    return new Promise((resolve, reject) => {
      const waiting = new AbortController();
      const timer = setTimeout(() => waiting.abort(), MICROPHONE_WAIT);
      navigator.locks.request("vcstage-microphone", { signal: waiting.signal }, () => {
        clearTimeout(timer);
        return new Promise((free) => resolve(free));
      }).catch((e) => {
        clearTimeout(timer);
        if (e.name === "AbortError") reject(fail("上一個還沒做完，請等一下。", "busy"));
        else resolve(() => {});   // a page that may not use locks. The shell still looks
      });
    });
  }

  async function openMicrophone(use) {
    if (!window.isSecureContext) {   // http from another computer: the browser gives no microphone
      throw fail(`只有開這個專案的電腦可以用${use}。如果這就是那台電腦，請改用 127.0.0.1 的網址打開。`, "not_this_computer");
    }
    try {
      return await navigator.mediaDevices.getUserMedia({ audio: true });
    } catch (e) {
      if (e.name === "NotAllowedError") {
        throw fail("沒有麥克風的權限。請按網址列左邊的圖示，允許使用麥克風，再試一次。", "microphone_blocked");
      }
      if (e.name === "NotFoundError") {
        throw fail("找不到麥克風。請接上麥克風，再試一次。", "no_microphone");
      }
      throw fail("麥克風打不開，可能有別的程式正在用。請關掉那個程式，再試一次。", "microphone_failed");
    }
  }

  async function transcribe(recording) {
    const response = await send("/api/ai/listen", recording.type, recording);
    const result = await response.json().catch(() => {
      throw fail("文字沒有傳完，請再試一次。", "network");
    });
    return result.text;
  }

  async function listen() {
    refuseWhenMicrophoneIsUsed();
    listening = true;
    let microphone, timer;
    let free = () => {};
    const close = () => {
      clearTimeout(timer);
      microphone?.getTracks().forEach((track) => track.stop());
    };
    try {
      if (navigator.locks) free = await takeMicrophone();
      microphone = await openMicrophone("語音輸入");
      const recorder = new MediaRecorder(microphone);
      const parts = [];
      const recorded = new Promise((resolve, reject) => {
        recorder.ondataavailable = (e) => parts.push(e.data);
        recorder.onstop = resolve;   // also when the microphone is unplugged
        recorder.onerror = () => reject(fail("錄音中斷了，請再試一次。", "recording_failed"));
      }).finally(close);
      recorder.start();
      const text = recorded
        .then(() => transcribe(new Blob(parts, { type: recorder.mimeType })))
        .finally(() => { listening = false; free(); });
      text.catch(() => {});   // after the automatic stop, the page can ask for the error later
      const stop = () => {
        if (recorder.state !== "inactive") recorder.stop();
        return text;
      };
      timer = setTimeout(stop, RECORDING_LIMIT);
      return { finished: recorded.then(() => {}, () => {}), stop };
    } catch (e) {
      close();
      listening = false;
      free();
      throw typeof e.code === "string" ? e   // the code of a browser error is a number
        : fail("這個瀏覽器不能錄音，請改用 Chrome。", "recording_failed");
    }
  }

  // The sound of the microphone for a live function, such as 即時字幕. The shell has the same rate in shell/ai_live.py.
  const SOUND_RATE = 24000;      // points in a second. The browser changes the sound of the microphone to this
  const SOUND_PART = 2400;       // points: 0.1 s in each message to the shell
  const SOUND_END_TIME = 500;    // ms. How long a stop waits for the last sound of the microphone

  // This runs in the sound thread of the browser. It makes PCM16, and after a message it gives its rest and then null.
  const SOUND_SENDER = `registerProcessor("vcstage-microphone-sound", class extends AudioWorkletProcessor {
    constructor() {
      super();
      this.part = new Int16Array(${SOUND_PART});
      this.length = 0;
      this.port.onmessage = () => { this.ended = true; this.send(); this.port.postMessage(null); };
    }
    send() {
      if (this.length) this.port.postMessage(this.part.slice(0, this.length).buffer);
      this.length = 0;
    }
    process([[points = []]]) {
      if (this.ended) return false;
      for (const point of points) {
        this.part[this.length++] = Math.round(Math.max(-1, Math.min(1, point)) * 32767);
        if (this.length === this.part.length) this.send();
      }
      return true;
    }
  });`;

  // The sound of the microphone in parts. Nothing goes out before start().
  async function openSound(context, microphone, send) {
    const address = URL.createObjectURL(new Blob([SOUND_SENDER], { type: "text/javascript" }));
    try {
      await context.audioWorklet.addModule(address);
    } finally {
      URL.revokeObjectURL(address);
    }
    const sender = new AudioWorkletNode(context, "vcstage-microphone-sound", { channelCount: 1, channelCountMode: "explicit" });
    let ended;
    const allSent = new Promise((resolve) => { ended = resolve; });
    sender.port.onmessage = ({ data }) => data ? send(data) : ended();
    return {
      start() {
        context.createMediaStreamSource(microphone).connect(sender);
        sender.connect(context.destination);   // it is silent, but without it a browser can leave the sender out
      },
      end() {
        sender.port.postMessage("end");
        setTimeout(ended, SOUND_END_TIME);
        return allSent;
      },
    };
  }

  // The microphone of one live function, from its lock to its end. use: the Chinese name of the function. send(part) gets
  // the sound. onLost({ code, message }) comes when the microphone is unplugged, not after our own end() or release().
  function liveMicrophone(use, { send, onLost }) {
    let microphone, context, sound;
    let free = () => {};
    let ending = false, released = false;
    const close = () => {
      microphone?.getTracks().forEach((track) => track.stop());
      if (context && context.state !== "closed") context.close().catch(() => {});
    };
    const lose = () => {
      if (ending || released) return;
      onLost({ code: "microphone_lost", message: `麥克風中斷了，可能是拔掉了，所以${use}停止了。請接好麥克風，再按一次。` });
    };
    return {
      async open() {   // no sound goes out before start()
        if (navigator.locks) free = await takeMicrophone();
        if (released) return free();   // stopped while it waited
        microphone = await openMicrophone(use);
        if (released) return close();   // stopped while the browser asked the user
        microphone.getTracks().forEach((track) => { track.onended = lose; });
        context = new AudioContext({ sampleRate: SOUND_RATE });
        sound = await openSound(context, microphone, send);
      },
      start: () => sound.start(),
      async end() {   // it returns when the last sound went out. The lock stays until release()
        ending = true;
        await sound.end();
        close();
      },
      release() {   // at once, also before open() is ready
        released = true;
        close();
        free();
      },
    };
  }

  // The player of the sound of a live function: PCM16, one channel, SOUND_RATE. It plays the parts one after the other.
  const PLAY_AHEAD = 0.1;        // seconds between a part that comes to a silent player and its sound, so small delays make no gap

  function livePlayer() {
    let context;
    let next = 0;                // when the next part starts, on the clock of context
    let stopped = false;
    let allPlayed = () => {};
    const playing = new Set();   // the parts that did not end yet
    return {
      play(part) {   // an ArrayBuffer. It returns at once
        if (stopped || !part.byteLength) return;
        context ??= new AudioContext({ sampleRate: SOUND_RATE });
        const points = Float32Array.from(new Int16Array(part), (point) => point / 32768);
        const buffer = context.createBuffer(1, points.length, SOUND_RATE);
        buffer.copyToChannel(points, 0);
        const source = context.createBufferSource();
        source.buffer = buffer;
        source.connect(context.destination);
        source.onended = () => {
          playing.delete(source);
          if (!playing.size) allPlayed();
        };
        playing.add(source);
        if (next <= context.currentTime) next = context.currentTime + PLAY_AHEAD;
        source.start(next);
        next += buffer.duration;
      },
      ended: () => new Promise((resolve) => {   // when all parts until now played, or at stop()
        allPlayed = resolve;
        if (!playing.size) resolve();
      }),
      stop() {   // silent at once, and for good
        stopped = true;
        playing.forEach((source) => source.stop());
        playing.clear();
        if (context && context.state !== "closed") context.close().catch(() => {});
        allPlayed();
      },
    };
  }

  // One live function, from the click of the user to its end: the microphone, the WebSocket to VCStage, the stop and the
  // end. The other side is Page in shell/ai_live.py: it also has the form of the messages. These are the parts of a function:
  //   use: its Chinese name. path: its address after /api/ai/. running: its own set, with { stop() } until its end.
  //   settings: what goes with the start. The shell checks them. onMessage(message) gets the messages of the function.
  //   onBreak(): VCStage is gone without an end. noBrowser: the code when this browser cannot do it.
  //   player: a livePlayer() for the sound from VCStage, or nothing. With it, the end comes after the last sound, and the
  //   second stop() of the user is silent at once. The first one never is, also when the microphone was off before it.
  async function live({ use, path, running, settings, onMessage, onBreak, noBrowser, player }) {
    refuseWhenMicrophoneIsUsed();
    let socket, end;
    let lost = null;   // the end when the microphone is gone. What VCStage still has comes first
    let result = null;   // the end from VCStage, while the last sound still plays
    let started = false, stopping = false, pressed = false, over = false;
    const finished = new Promise((resolve) => { end = resolve; });
    const microphone = liveMicrophone(use, {
      send: (part) => {
        if (socket.readyState === WebSocket.OPEN) socket.send(part);
      },
      onLost: (why) => {
        lost = why;
        if (started) endMicrophone();
        else failStart(fail(why.message, why.code));
      },
    });
    const finish = (code, message) => {
      if (over) return;
      over = true;
      running.delete(current);
      microphone.release();
      player?.stop();
      socket?.close();   // the shell then closes its connection to the router at once
      end({ code, message });
    };
    const finishAfterSound = (code, message) => {
      if (!player) return finish(code, message);
      result = { code, message };
      microphone.end();
      player.ended().then(() => finish(code, message));
    };
    const endMicrophone = () => {
      if (stopping || result) return;
      stopping = true;
      microphone.end().then(() => {
        if (!over && !result) socket.send(JSON.stringify({ type: "stop" }));   // the shell gives the last part, and then the end
      });
    };
    const stop = () => {   // only for the user: the second one is silent at once
      if (!over && (!started || (player && pressed))) {
        const { code, message } = result ?? lost ?? { code: "stopped", message: `${use}停止了。` };
        finish(code, message);
      } else if (!over) {
        pressed = true;
        endMicrophone();
      }
      return finished;
    };
    const current = { stop };
    running.add(current);

    let failStart;
    const startFailed = new Promise((_, reject) => { failStart = reject; });
    startFailed.catch(() => {});   // after the start, nobody waits for it
    const connect = () => new Promise((resolve, reject) => {
      socket = new WebSocket(`${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/api/ai/${path}`);
      socket.binaryType = "arraybuffer";
      const lose = (code, message) => {
        if (started) finishAfterSound(code, message);
        else reject(fail(message, code));
      };
      socket.onopen = () => socket.send(JSON.stringify({ type: "start", ...settings }));
      socket.onmessage = ({ data }) => {
        if (over || result) return;
        if (typeof data !== "string") {
          player?.play(data);
          return;
        }
        const message = JSON.parse(data);
        if (message.type === "started") {
          started = true;
          resolve();
        } else if (message.type === "ended") {
          lose(lost?.code ?? message.code, lost?.message ?? message.message);
        } else {
          onMessage(message);
        }
      };
      socket.onclose = () => {   // without "ended": VCStage stopped
        if (over || result) return;
        try {
          onBreak?.();
        } finally {
          lose(lost?.code ?? "network", lost?.message ?? NO_SHELL);
        }
      };
    });
    const open = async () => {
      await microphone.open();
      if (over) return;
      await connect();
      if (!stopping) microphone.start();
    };
    try {
      await Promise.race([open(), finished, startFailed]);   // a stop does not wait, and it is not a failure
      return { finished, stop };
    } catch (e) {
      finish("failed", "");   // nobody gets this one: the page gets the error
      throw typeof e.code === "string" ? e   // the code of a browser error is a number
        : fail(`這個瀏覽器不能用${use}，請改用 Chrome。`, noBrowser);
    }
  }

  // 即時字幕. The rules are in shell/ai_captions.py: it also has the form of the messages.
  async function captions({ onText, languages, keywords } = {}) {
    captionsUsed = true;
    let words = { text: "", draft: "" };
    const show = (text, draft) => {
      words = { text, draft };
      onText?.({ text, draft });
    };
    return live({
      use: "即時字幕",
      path: "captions",
      running: captioning,
      settings: { languages, keywords },
      onMessage: ({ type, text, draft }) => {
        if (type === "words") show(text, draft);
      },
      onBreak: () => {
        if (words.draft) show(words.text + words.draft, "");   // it does not change any more
      },
      noBrowser: "captions_failed",
    });
  }

  const stopCaptions = () => {
    captionsUsed = true;
    captioning.forEach(({ stop }) => stop());
  };

  // 即時口譯. The rules are in shell/ai_interpret.py: it also has the form of the messages.
  // The first stop() ends the microphone, and the last translation still plays. The second one is silent at once.
  async function interpret({ onText } = {}) {
    return live({
      use: "即時口譯",
      path: "interpret",
      running: interpreting,
      settings: {},
      onMessage: ({ type, text, original }) => {
        if (type === "words") onText?.({ text, original });
      },
      noBrowser: "interpret_failed",
      player: livePlayer(),
    });
  }

  const stopInterpreting = () => interpreting.forEach(({ stop }) => stop());

  return {
    yesNo,
    choose,
    score,
    speak,
    stopSpeaking,
    listen,
    captions,
    stopCaptions,
    interpret,
    stopInterpreting,
  };
})();
