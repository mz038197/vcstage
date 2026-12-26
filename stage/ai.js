// ai.js：網頁朗讀、語音輸入、即時字幕、即時通話、即時口譯和決策的唯一入口。
// 它把內容送到殼層的 /api/ai/ 下面，每一種功能有自己的網址。課堂金鑰由殼層處理，網頁裡沒有金鑰。
// 規則都在殼層：共用的在 shell/ai.py 和 shell/ai_live.py（即時的功能），每一種功能的在 shell/ai_speak.py、
// shell/ai_listen.py、shell/ai_captions.py、shell/ai_call.py、shell/ai_interpret.py 和 shell/ai_decide.py。
// 要改這個檔案，也要一起看那裡。
//
// 失敗時都丟出 Error：message 是可以直接給使用者看的中文說明，code 給程式判斷（例如 "busy"）。
// 即時字幕、即時通話和即時口譯開始以後才失敗時，不丟出 Error，原因在 finished。
//
// 每一種功能的規則：
//   - 只在使用者按了以後才呼叫。不可以在打開網頁時或用計時器自動呼叫，因為會用掉額度。
//   - 同一種一次一個。上一個還沒做完時，code 是 "busy"。
//   - 等待時讓開始的按鈕不能按，按鈕上顯示「處理中…」。最多等 60 秒，超過時 code 是 "time_limit"。
//     即時字幕、即時通話和即時口譯的等待不一樣，寫在它們自己的部分。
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
//   - 即時通話或即時口譯進行中不能用，code 是 "busy"。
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
//   - 即時字幕、即時通話或即時口譯進行中不能用，code 是 "busy"。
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
//   - 按了開始，到「正在聽」出現以前說的話，不會變成字。所以網頁也要在按鈕旁邊請使用者等「正在聽」出現再說話。
//   - 「停止」按鈕永遠可以按，等待時也一樣。等待時被停止，不算失敗：ai.captions 不丟出 Error，finished 的 code 是 "stopped"。
//   - 一次一個，也不能和語音輸入、即時通話或即時口譯同時用：第二個的 code 是 "busy"。可以同時朗讀，但是喇叭的聲音可能變成字幕。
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
//     "busy"                上一個還沒做完，或正在用語音輸入、即時通話或即時口譯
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
//   <small>聲音會送到 AI 服務轉成字幕。請等「正在聽」出現再說話。</small>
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
//
// 即時通話：使用者和 AI 用聲音對話，像講電話。AI 可以用你列出的工具。規則在 shell/ai_call.py 和 shell/ai_call_tools.py。
//   const call = await ai.call({ instructions: "你是點心店的店長。" });   // 接通就回來。只有 instructions 一定要寫
//   ai.stopCall();                          // 掛斷。接通以前的等待和通話中都可以用。沒有通話時也可以呼叫
//   call.stop();                            // 一樣是掛斷，可以呼叫很多次
//   const { code, message } = await call.finished;   // 等它結束。message 是結束的原因，可以直接顯示
//   await ai.call({ instructions, tools, onWords, onTool, onMicrophoneOff, greeting: false, words: false, languages: ["ja", "zh-tw"], voice: "cedar" });   // 全部的選項
//   - instructions：AI 是誰、要做什麼。VCStage 會在前面加上固定的規則，所以不用再寫：說話簡短，
//     改資料以前先複誦並等對方同意，工具失敗時照實說，缺少值時問使用者。
//   - AI 說的語言：平常是台灣中文。要說別的語言時，在 instructions 明白寫，例如「你是英文老師，請用英文和我聊天」。
//     從第一句話開始，整通電話就都用那個語言，包括打招呼、複誦和說明失敗。只寫「你是英文老師」不算，AI 還是說台灣中文。
//     使用者說別的語言，或在通話中要求換語言時，AI 不跟著換。要讓他換時，在 instructions 寫明可以換。
//     這是給 AI 的指示，不是鎖，所以 AI 偶爾可能沒有照做。
//   - greeting：不寫時 AI 先打招呼。false 是等使用者先說話。
//   - voice：marin（預設）、cedar、alloy、ash、ballad、coral、echo、sage、shimmer、verse。
//   - 雙方的文字每次有變化，就呼叫 onWords(turns)。turns 是全部的話，照順序，每一句是 { who, text, done }。
//     who 是 "user" 或 "ai"。done 是 true 時，這一句不會再有新的字。每次都是全部，所以直接換掉畫面上的字，不要接在後面。
//     words 是 false 時只有聲音，不會呼叫 onWords。
//     字會轉成台灣繁體，少數字可能轉錯，例如「余先生」變成「餘先生」。languages 可以讓它不轉。工具的值和結果不轉。
//   - languages：雙方會說的語言。不寫時是 ["zh-tw", "en"]，所以英文會話不用寫。用小寫的代碼，1 到 10 個。
//     日文會話要寫 ["ja", "zh-tw"]，使用者說的日文才比較容易寫對，日文的漢字也不會被改壞。
//     有 "zh-tw"，而且沒有日文或其他中文時，雙方的字才轉成台灣繁體。不轉時，字照 AI 服務給的顯示，所以中文可能有簡體字。
//     它不改變 AI 說的語言，那要寫在 instructions。words 是 false 時沒有作用，但是格式還是要對。
//   - onMicrophoneOff：接通以後，麥克風關掉而通話還沒結束時呼叫一次，不管是使用者掛斷，或麥克風斷了。
//     從這時起，網頁不可以再顯示「通話中」。自己結束、斷線或出錯時，通話直接結束，只有 finished。
//   - 使用者可以插話，AI 的聲音馬上停。被打斷的那一句，文字是照播放的時間估計的，可能差幾個字。
//   - 網頁要在按鈕旁邊寫明「聲音會送到 AI 服務」、「這是 AI 的聲音」和「建議戴耳機」，按以前就看得到。
//   - 「掛斷」按鈕永遠可以按，等待時也一樣。等待時掛斷，不算失敗：ai.call 不丟出 Error，finished 的 code 是 "stopped"。
//   - 會自己結束：一次最多 15 分鐘、連續 3 分鐘沒有人說話，或下課。斷線或出錯時也會結束。
//     網頁不可以自己重撥，要由使用者再按一次。新的一通不記得上一通。
//   - 關掉或重新整理網頁時，馬上掛斷。stage/ 裡的檔案改變時，VCStage 會重新整理網頁，所以也會掛斷。改資料庫不會。
//   - 一次一通，也不能和語音輸入、即時字幕或即時口譯同時用：第二個的 code 是 "busy"。
//   - 通話開始時，這個網頁的朗讀會停止。別的分頁已經在播的朗讀不會停。通話中呼叫 ai.speak，code 是 "busy"。決策照常能用。
//   - VCStage 不存聲音和文字。
//
//   通話的工具：tools 是一個清單，AI 只能用裡面的。會刪除或大量修改資料的工具不可以放進來，因為 AI 可能聽錯，也可能忘了先問。
//   - 文字是「我的工具」的英文名字，例如 "order_snack"。VCStage 執行它，檔案在 tools/。
//   - 物件是網頁自己的功能，由網頁執行：{ name, title, purpose, values: [{ name, label, type, required }], run }
//     一定要寫的是 name、purpose 和 run。每一個值一定要寫 name 和 type。
//     name 是英文名字，title 和 label 是中文名稱。AI 看 purpose 決定什麼時候用。
//     值的 type 是 "text"（文字）、"integer"（整數）、"decimal"（小數）或 "yes_no"（是或否）。
//     required 是 false 時可以不填。沒有填的值，run 收到的物件裡沒有它。
//   - run({ kind }) 收到一個物件，裡面是填好的值。它可以是 async。用 return 告訴 AI 結果。沒有 return 時，AI 只知道做完了。
//   - 給 AI 的結果最多 2000 字，後面的會拿掉。兩種工具都一樣。
//   - 兩種工具都最多 30 秒，超過時算失敗。網頁的功能停不下來，超過以後可能還在瀏覽器裡執行，做完以前同樣的呼叫不會再做。
//   - 一次做一個，照順序。同一個工具、同樣的值還沒有結果時，不會再做一次。所以要能一次訂兩份一樣的，就加一個數量的值。
//   - onTool({ name, title, state, message })：state 是 "started"、"done" 或 "failed"。title 是中文名稱。
//     message 只有 "failed" 時才有，是完整的原因。顯示它，使用者才能告訴 Coding Agent。
//   - 通話結束時，已經開始的工具會做完，還沒開始的不會做。這時 onTool 不會再說做完了，所以 finished 以後，網頁要自己拿掉「正在使用」。
//
//   結束的 code（在 finished）：
//     "stopped"             使用者掛斷了
//     "time_limit_reached"  到 15 分鐘
//     "no_activity"         3 分鐘沒有人說話
//     "class_ended"         下課了
//     "replaced"            在別的地方打了新的一通
//     "microphone_lost"     麥克風中途斷了。接通以前就斷時，是丟出 Error
//     "network"、"failed"、"too_many"   斷線、AI 服務出錯，或太多人在用
//     "not_open"、"key_rejected"        老師關掉了模型，或課堂金鑰不能用了
//   不能開始的 code（丟出 Error）：
//     "microphone_blocked"、"no_microphone"、"microphone_failed"   沒有權限、沒有麥克風、麥克風打不開
//     "busy"                上一個還沒做完，或正在用語音輸入、即時字幕或即時口譯
//     "not_open"            老師還沒開放即時通話，要問老師
//     "class_not_started"   課堂還沒開始
//     "key_missing"、"key_rejected"   沒有課堂金鑰，或金鑰不對、過期
//     "no_instructions"     沒有寫 instructions
//     "unknown_voice"       沒有這個聲音，message 會列出可以用的
//     "wrong_languages"     languages 的格式不對，message 會說怎麼寫
//     "wrong_tools"         tools 有一個不能用，例如名字不存在、重複，或格式不對。message 會說是哪一個、怎麼改
//     "bad_request"         greeting 或 words 不是 true 或 false
//     "time_limit"          15 秒還沒接通
//     "failed"              AI 服務不能用。也可能是它不認識 languages 裡的代碼
//     "call_failed"         這個瀏覽器不能用
//     另外有 "network"、"too_many" 和 "not_this_computer"
//
// 例子（即時通話）：
//   先做好「我的工具」的「登記點心」（tools/order_snack.py）。沒有它時，code 是 "wrong_tools"，電話打不通。
//   <button id="callButton">打電話給店長</button>
//   <button id="hangUpButton">掛斷</button>
//   <small>聲音會送到 AI 服務。這是 AI 的聲音。建議戴耳機。</small>
//   <p id="callStatus" role="status"></p>
//   <p id="toolStatus" role="status"></p>
//   <p id="menu"></p>
//   <p id="callWords" style="white-space: pre-wrap"></p>
//   <script src="ai.js"></script>
//   <script>
//     const SNACKS = { 熱的: "雞蛋糕、紅豆湯", 冰的: "布丁、仙草" };
//     const showMenu = {
//       name: "show_menu",
//       title: "顯示菜單",
//       purpose: "客人想知道有什麼點心時，在畫面上顯示菜單。",
//       values: [{ name: "kind", label: "種類，只能是「熱的」、「冰的」或「全部」", type: "text" }],
//       run: ({ kind }) => {
//         menu.textContent = SNACKS[kind] ?? Object.values(SNACKS).join("、");
//         return `畫面上的菜單：${menu.textContent}`;   // AI 會看到這一句
//       },
//     };
//     hangUpButton.onclick = () => ai.stopCall();
//     callButton.onclick = async () => {
//       callButton.disabled = true;
//       callStatus.textContent = "接通中…";
//       toolStatus.textContent = "";
//       callWords.textContent = "";
//       try {
//         const call = await ai.call({
//           instructions: "你是點心店的店長。客人要訂點心時，問客人的名字和要哪一種點心，再登記。",
//           tools: ["order_snack", showMenu],   // 一個「我的工具」和一個網頁的功能
//           onWords: (turns) => {
//             callWords.textContent = turns.map(({ who, text }) => `${who === "ai" ? "店長" : "你"}：${text}`).join("\n");
//           },
//           onTool: ({ title, state, message }) => {
//             toolStatus.textContent = { started: `正在使用：${title}`, done: "", failed: message }[state];
//           },
//           onMicrophoneOff: () => { callStatus.textContent = "正在結束，麥克風已經關了。"; },
//         });
//         callStatus.textContent = "通話中";
//         const end = await call.finished;
//         callStatus.textContent = end.message;   // 結束的原因
//       } catch (e) {
//         callStatus.textContent = e.message;
//       } finally {
//         callButton.disabled = false;
//         if (toolStatus.textContent.startsWith("正在使用")) toolStatus.textContent = "";
//       }
//     };
//   </script>
//
// 即時口譯：說一種語言，馬上聽到另一種語言，也看到譯文。規則在 shell/ai_interpret.py。
//   const interpreting = await ai.interpret({ to: "en", onText });   // 開始聽就回來。全部的選項都可以不寫
//   ai.stopInterpreting();                  // 停止。開始以前的等待和進行中都可以用。沒有即時口譯時也可以呼叫
//   interpreting.stop();                    // 一樣是停止
//   const { code, message } = await interpreting.finished;   // 等它結束，聲音也播完。message 是結束的原因，可以直接顯示
//   await ai.interpret({ to: "zh", onText, onMicrophoneOff, sound: false, original: true });   // 全部的選項
//   - to：要翻成的語言，不寫時是 "en"。只能用這些代碼："en"（英文）、"ja"（日文）、"ko"（韓文）、"zh"（中文）、
//     "es"（西班牙文）、"fr"（法文）、"de"（德文）、"pt"（葡萄牙文）、"it"（義大利文）、"ru"（俄文）、"hi"（印地文）、
//     "id"（印尼文）、"vi"（越南文）。"zh-tw" 和 "zh" 一樣。不用寫說話的人用什麼語言，AI 會自己聽出來。
//   - 翻成中文時，譯文會轉成台灣繁體，少數字可能轉錯。不能轉換的電腦（例如 Windows ARM）可能顯示簡體。原文不會轉。
//   - 譯文或原文每次有變化，就呼叫 onText({ text, original })。text 是到現在為止的全部譯文，所以直接換掉畫面上的字，不要接在後面。
//   - sound：不寫時是 true，會播出翻譯的聲音。false 是只有譯文，用掉的額度一樣。不能選聲音，它會模仿說話的人的語氣。
//   - original：不寫時是 false，onText 的 original 是空的。true 時，original 是到現在為止的全部原文，也會多用額度。
//   - onMicrophoneOff：麥克風關掉時呼叫一次，不管是使用者停止、自己停，或麥克風斷了。這時最後的聲音可能還在播。
//     從這時起，網頁不可以再顯示「正在口譯」。沒有聲音要播時，會直接結束，可能只有 finished。
//   - 一次只翻一個方向。兩個人說不同的語言時，放兩個按鈕，一個方向一個。要換方向或換語言，先停止，再開始。
//   - 第一次停止：麥克風關掉，最後一句還會翻譯，聲音播完才結束。等最後一句最多等 8 秒。
//     還沒播的聲音太多時，會跳過長的安靜，但是不會跳過說的話。
//   - 再停止一次：馬上安靜，也馬上結束，還沒來的譯文就沒有了。用 stop() 或 ai.stopInterpreting() 都一樣。
//   - 會自己停：一次最多 15 分鐘、連續 3 分鐘沒有新的譯文，或下課。斷線或出錯時也會停，不會自動重連。
//     已經收到的聲音會播完，已經出現的譯文會留著。自己停的時候，最後一刻說的話可能沒有翻譯。
//     網頁不可以自己再開始，要由使用者再按一次。
//   - 說的就是要翻成的語言時，可能沒有聲音，也沒有譯文。
//   - 關掉或重新整理網頁時，馬上停。stage/ 裡的檔案改變時，VCStage 會重新整理網頁，所以也會停。改資料庫不會。
//   - 網頁要在按鈕旁邊寫明「聲音會送到 AI 服務翻譯。翻譯是 AI 語音，會模仿說話的人的語氣。」，按以前就看得到。
//     進行中顯示「正在口譯」，onMicrophoneOff 或 finished 以後就不要再顯示，因為麥克風已經關了。
//   - 按了開始，到「正在口譯」出現以前說的話，不會翻譯。所以網頁也要請使用者等「正在口譯」出現再說話。
//   - 建議聽的人戴耳機。用喇叭時，麥克風可能聽到翻譯的聲音，又翻譯一次。
//   - 「停止」按鈕永遠可以按，等待時也一樣。等待時被停止，不算失敗：ai.interpret 不丟出 Error，finished 的 code 是 "stopped"。
//   - 一次一個，也不能和語音輸入、即時字幕或即時通話同時用：第二個的 code 是 "busy"。這個網頁在最後一句播完以前，也算還在用。
//   - 口譯開始時，這個網頁的朗讀會停止。別的分頁已經在播的朗讀不會停。進行中呼叫 ai.speak，code 是 "busy"。決策照常能用。
//   - VCStage 不存聲音和文字。
//
//   結束的 code（在 finished）：
//     "stopped"             使用者停止了
//     "time_limit_reached"  到 15 分鐘
//     "no_words"            3 分鐘沒有新的譯文
//     "class_ended"         下課了
//     "replaced"            在別的地方開始了新的口譯
//     "microphone_lost"     麥克風中途斷了。開始以前就斷時，是丟出 Error
//     "network"、"failed"、"too_many"   斷線、AI 服務出錯，或太多人在用
//     "not_open"、"key_rejected"        老師關掉了模型，或課堂金鑰不能用了
//   不能開始的 code（丟出 Error）：
//     "microphone_blocked"、"no_microphone"、"microphone_failed"   沒有權限、沒有麥克風、麥克風打不開
//     "busy"                上一個還沒做完，或正在用語音輸入、即時字幕或即時通話
//     "not_open"            老師還沒開放即時口譯，要問老師
//     "class_not_started"   課堂還沒開始
//     "key_missing"、"key_rejected"   沒有課堂金鑰，或金鑰不對、過期
//     "unknown_language"    不能翻成 to 寫的語言，message 會列出可以用的
//     "bad_request"         sound 或 original 不是 true 或 false
//     "time_limit"          15 秒還不能開始
//     "failed"              AI 服務不能用
//     "interpret_failed"    這個瀏覽器不能用
//     另外有 "network"、"too_many" 和 "not_this_computer"
//
// 例子（即時口譯）：
//   <button id="toEnglishButton">我說中文，翻成英文</button>
//   <button id="toChineseButton">對方說話，翻成中文</button>
//   <button id="stopInterpretButton">停止口譯</button>
//   <small>聲音會送到 AI 服務翻譯。翻譯是 AI 語音，會模仿說話的人的語氣。請等「正在口譯」出現再說話。建議聽的人戴耳機。</small>
//   <p id="interpretStatus" role="status"></p>
//   <p id="interpretText" style="white-space: pre-wrap"></p>
//   <script src="ai.js"></script>
//   <script>
//     async function startInterpreting(to) {
//       toEnglishButton.disabled = toChineseButton.disabled = true;
//       interpretStatus.textContent = "準備中…";
//       const before = interpretText.textContent && interpretText.textContent + "\n";   // 上一次的譯文留著
//       try {
//         const interpreting = await ai.interpret({
//           to,
//           onText: ({ text }) => { interpretText.textContent = before + text; },
//           onMicrophoneOff: () => {   // 自己停的時候，聲音可能還在播
//             if (interpretStatus.textContent === "正在口譯") interpretStatus.textContent = "正在結束，麥克風已經關了。";
//           },
//         });
//         interpretStatus.textContent = "正在口譯";
//         const end = await interpreting.finished;
//         interpretStatus.textContent = end.message;   // 結束的原因
//       } catch (e) {
//         interpretStatus.textContent = e.message;
//       } finally {
//         toEnglishButton.disabled = toChineseButton.disabled = false;
//       }
//     }
//     toEnglishButton.onclick = () => startInterpreting("en");
//     toChineseButton.onclick = () => startInterpreting("zh");
//     stopInterpretButton.onclick = () => {
//       if (toEnglishButton.disabled && interpretStatus.textContent !== "準備中…") {   // 已經開始，還沒結束
//         interpretStatus.textContent = "正在停止，最後一句會播完。再按一次就馬上安靜。";
//       }
//       ai.stopInterpreting();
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
    // The voice of the 即時通話, or a 即時口譯 that would translate this one. The shell says it for the other tabs
    if (calling.size || interpreting.size) throw fail("上一個還沒做完，請等一下。", "busy");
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
  // A 即時通話 or a 即時口譯 needs no such exception: no 朗讀 is prepared during it, and this stops nothing else.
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
  const calling = new Set();       // the same for 即時通話 and ai.call()
  const interpreting = new Set();  // the same for 即時口譯 and ai.interpret()

  // 語音輸入, 即時字幕, 即時通話 and 即時口譯 do not use the microphone together. In this page, listening, captioning, calling
  // and interpreting say who has it. The shell does not know of a recording before it ends, so this lock of the browser is for the other tabs of VCStage.
  // The browser frees it when the page goes away. It returns the function that frees it.
  const MICROPHONE_WAIT = 1000;    // ms. The one before can be at its end

  function refuseWhenMicrophoneIsUsed() {
    if (listening || captioning.size || calling.size || interpreting.size) throw fail("上一個還沒做完，請等一下。", "busy");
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

  async function openMicrophone(use, audio = true) {
    if (!window.isSecureContext) {   // http from another computer: the browser gives no microphone
      throw fail(`只有開這個專案的電腦可以用${use}。如果這就是那台電腦，請改用 127.0.0.1 的網址打開。`, "not_this_computer");
    }
    try {
      return await navigator.mediaDevices.getUserMedia({ audio });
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

  // The sound of the microphone for a live function: 即時字幕, 即時通話 or 即時口譯. The shell has the same rate in shell/ai_live.py.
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
  // the sound. onLost({ code, message }) comes when the microphone is unplugged, not after our own end(), off() or release().
  // audio: what the function asks of the browser for this microphone.
  function liveMicrophone(use, { audio, send, onLost }) {
    let microphone, context, sound;
    let free = () => {};
    let ending = false, off = false, released = false;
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
        microphone = await openMicrophone(use, audio);
        if (released) return close();   // stopped while the browser asked the user
        microphone.getTracks().forEach((track) => { track.onended = lose; });
        context = new AudioContext({ sampleRate: SOUND_RATE });
        sound = await openSound(context, microphone, (part) => {
          if (!off) send(part);
        });
      },
      start: () => sound.start(),
      async end() {   // it returns when the last sound went out. The lock stays until release()
        ending = true;
        await sound.end();
        close();
      },
      off() {   // at once: the last sound is lost. The lock stays until release()
        ending = off = true;
        close();
      },
      release() {   // at once, also before open() is ready
        released = true;
        close();
        free();
      },
    };
  }

  // One live function, from its start to its end: the microphone, the connection to the shell, and the object for the page.
  // Each function gives:
  //   use, path          its Chinese name, and its entry in the shell
  //   running            the Set that has it until its end: { stop() }
  //   settings           what the shell gets first. The shell checks them
  //   stoppedText        the message after a stop before the start, or after the second stop with playRest(). Else the shell gives it
  //   unusable           the code when this browser cannot do it
  //   audio              what it asks of the browser for the microphone. Not needed
  //   take(message, tell)   a message of the shell that is not the start or the end. tell(message) answers it
  //   hear(sound)        sound of the shell, as an ArrayBuffer
  //   beforeStop(microphone)   what a stop does before the shell gets it. The stop waits for its promise
  //   cutOff()           the connection ended, and the shell gave no reason
  //   microphoneOff()    after the start, once, when the microphone is off and the function did not end yet
  //   playRest()         after the end, what the user still hears. The end waits for its promise. With it, the second stop() of
  //                      the user ends all at once. The first one never does, also when the microphone was off before it
  //   open(), close()    at its start and at its end, for what the function has of its own
  async function live({ use, path, running, settings, stoppedText, unusable, audio, take, hear, beforeStop, microphoneOff, cutOff, playRest, open, close }) {
    refuseWhenMicrophoneIsUsed();
    let socket, end;
    let lost = null;   // the end when the microphone is gone. What VCStage still has comes first
    let result = null;   // the end from the shell, while playRest() goes on
    let started = false, stopping = false, pressed = false, toldOff = false, over = false;
    const finished = new Promise((resolve) => { end = resolve; });
    const send = (data) => {
      if (socket.readyState === WebSocket.OPEN) socket.send(data);
    };
    const tell = (message) => send(JSON.stringify(message));
    const microphone = liveMicrophone(use, {
      audio,
      send,
      onLost: (why) => {
        lost = why;
        if (started) {
          endMicrophone();
          if (playRest) tellMicrophoneOff();   // its last sound can take a moment. Without playRest(), the stop goes out first
        } else failStart(fail(why.message, why.code));
      },
    });
    const tellMicrophoneOff = () => {   // last in each place: an error of the page then stops nothing else
      if (over || toldOff) return;
      toldOff = true;
      microphoneOff?.();
    };
    const finish = (code, message) => {
      if (over) return;
      over = true;
      running.delete(current);
      microphone.release();
      close?.();
      socket?.close();   // the shell then closes its connection to the router at once
      end({ code, message });
    };
    const finishAfterRest = (code, message) => {
      if (!playRest) return finish(code, message);
      result = { code, message };
      microphone.end().then(tellMicrophoneOff);
      playRest().then(() => finish(code, message));
    };
    const endMicrophone = () => {
      if (stopping || result) return;
      stopping = true;
      beforeStop(microphone).then(() => {
        if (!over && !result) tell({ type: "stop" });   // the shell gives the end, and what comes before it
        tellMicrophoneOff();
      });
    };
    const stop = () => {   // only for the user
      if (over) return finished;
      if (!started || (playRest && pressed)) {
        const { code, message } = result ?? lost ?? { code: "stopped", message: stoppedText };
        finish(code, message);
      } else {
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
      socket = new WebSocket(`${location.protocol === "https:" ? "wss" : "ws"}://${location.host}${path}`);
      socket.binaryType = "arraybuffer";
      const lose = (code, message) => {
        if (started) finishAfterRest(code, message);
        else reject(fail(message, code));
      };
      socket.onopen = () => tell({ type: "start", ...settings });
      socket.onmessage = ({ data }) => {
        if (over || result) return;
        if (typeof data !== "string") {
          hear?.(data);
          return;
        }
        const message = JSON.parse(data);
        if (message.type === "started") {
          started = true;
          resolve();
        } else if (message.type === "ended") {
          lose(lost?.code ?? message.code, lost?.message ?? message.message);
        } else {
          take(message, tell);
        }
      };
      socket.onclose = () => {   // without "ended": VCStage stopped
        if (over || result) return;
        try {
          cutOff?.();
        } finally {
          lose(lost?.code ?? "network", lost?.message ?? NO_SHELL);
        }
      };
    });
    const begin = async () => {
      open?.();
      await microphone.open();
      if (over) return;
      await connect();
      if (!stopping) microphone.start();
    };
    try {
      await Promise.race([begin(), finished, startFailed]);   // a stop does not wait, and it is not a failure
      return { finished, stop };
    } catch (e) {
      finish("failed", "");   // nobody gets this one: the page gets the error
      throw typeof e.code === "string" ? e   // the code of a browser error is a number
        : fail(`這個瀏覽器不能用${use}，請改用 Chrome。`, unusable);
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
      path: "/api/ai/captions",
      running: captioning,
      settings: { languages, keywords },
      stoppedText: "即時字幕停止了。",
      unusable: "captions_failed",
      take: ({ type, text, draft }) => {
        if (type === "words") show(text, draft);
      },
      beforeStop: (microphone) => microphone.end(),   // the last sound also becomes words
      cutOff: () => {
        if (words.draft) show(words.text + words.draft, "");   // it does not change any more
      },
    });
  }

  const stopCaptions = () => {
    captionsUsed = true;
    captioning.forEach(({ stop }) => stop());
  };

  // The sound of the AI, or of a translation, in the order in which it comes. It can come faster than it plays.
  const PLAY_DELAY = 0.05;   // s. After a silence, the first sound waits this long, so the next one is there in time

  // The AI service sends a translation with its silence, also when nobody speaks. After a stop, it sends many seconds of sound at
  // once, probably most of it silence. And without these limits, a break of the network would make each later translation late.
  const QUIET = 0.003;        // of 1. An estimate: no point of silence is louder, and soft words are. While nobody spoke, its sound was about 0
  const LONGEST_PAUSE = 0.5;  // s. When too much sound waits, the rest of a longer silence does not play
  const MOST_WAITING = 0.5;   // s. With less sound than this, all silence plays: it keeps the next words from a gap

  // shortensSilence: only for sound that comes without items, because the time of an item is then not the time in its sound.
  function soundPlayer({ shortensSilence = false } = {}) {
    const context = new AudioContext({ sampleRate: SOUND_RATE });
    const items = new Map();   // each sentence of the AI that did not end yet: its pieces { source, from, to }
    let silence = 0;           // points of silence since the last sound that is not quiet
    let free = 0;              // when the sound that waits is over, on the clock of context
    const playing = new Set();   // the sources that did not end yet
    let allPlayed = () => {};
    const endOf = (pieces) => pieces.at(-1).to;
    return {
      play(item, sound) {   // sound: PCM16 in an ArrayBuffer
        let points = Float32Array.from(new Int16Array(sound), (point) => point / 32768);
        if (context.state === "closed") return;
        const now = context.currentTime;
        const from = free > now ? free : now + PLAY_DELAY;
        if (shortensSilence) {
          let waiting = (from - now) * SOUND_RATE;
          points = points.filter((point) => {
            silence = Math.abs(point) > QUIET ? 0 : silence + 1;
            if (silence > LONGEST_PAUSE * SOUND_RATE && waiting > MOST_WAITING * SOUND_RATE) return false;
            waiting += 1;
            return true;
          });
        }
        if (!points.length) return;
        items.forEach((pieces, other) => {
          if (other !== item && endOf(pieces) <= now) items.delete(other);
        });
        const buffer = context.createBuffer(1, points.length, SOUND_RATE);
        buffer.copyToChannel(points, 0);
        const source = context.createBufferSource();
        source.buffer = buffer;
        source.connect(context.destination);
        free = from + buffer.duration;
        source.onended = () => {
          playing.delete(source);
          if (!playing.size) allPlayed();
        };
        playing.add(source);
        source.start(from);
        if (!items.has(item)) items.set(item, []);
        items.get(item).push({ source, from, to: free });
      },
      drop() {   // at once. It returns { item, ms } for each sentence that the user did not hear to its end
        const now = context.currentTime;
        const cut = [];
        items.forEach((pieces, item) => {
          if (endOf(pieces) <= now) return;
          const heard = pieces.reduce((sum, { from, to }) => sum + Math.max(0, Math.min(now, to) - from), 0);
          cut.push({ item, ms: Math.round(heard * 1000) });
          pieces.forEach(({ source }) => source.stop());
        });
        items.clear();
        free = 0;
        return cut;
      },
      ended: () => new Promise((resolve) => {   // when all the sound until now played
        allPlayed = resolve;
        if (!playing.size) resolve();
      }),
      close() {
        if (context.state !== "closed") context.close().catch(() => {});
      },
    };
  }

  // The functions of the page that the AI of a 即時通話 can use. The page runs them: the shell gets only the definition and,
  // later, the result. The rules are in shell/ai_call_tools.py: it also makes a result short enough for the AI.
  const RESULT_LIMIT = 100000;   // characters. A larger message could end the connection

  // tools: what the page gave to ai.call(). It returns { definitions, functions }: the list for the shell, and run of each name.
  function readTools(tools) {
    const functions = new Map();
    for (const tool of Array.isArray(tools) ? tools : []) {
      if (!tool || typeof tool !== "object" || Array.isArray(tool)) continue;   // the shell checks the rest
      if (typeof tool.run !== "function") {
        throw fail(`網頁的功能「${tool.name ?? ""}」沒有要執行的函式。請在 run 寫一個函式，例如 run: ({ kind }) => showMenu(kind)。`, "wrong_tools");
      }
      functions.set(tool.name, (values) => tool.run(values));
    }
    try {   // JSON leaves the functions out
      return { definitions: tools && JSON.parse(JSON.stringify(tools)), functions };
    } catch {
      throw fail("tools 裡只能寫文字、清單和物件，再加上每一個功能的 run。", "wrong_tools");
    }
  }

  // Run a function of the page. It returns the result for the shell: { ok: true, result } or { ok: false, message }, both as text.
  async function runForCall(run, values) {
    let result;
    try {
      result = await run(values);
    } catch (e) {
      let reason = "網頁的程式丟出了讀不懂的錯誤。";
      try {
        reason = String(e);
      } catch {}   // anything can be thrown
      return { ok: false, message: reason.slice(0, RESULT_LIMIT) };
    }
    if (result === undefined || result === null) return { ok: true };
    let text = result;
    if (typeof result !== "string") {
      try {
        text = JSON.stringify(result);
      } catch {}   // for example an object that holds itself
      if (typeof text !== "string") {
        return { ok: false, message: "函式做完了，但是它回傳的東西不能送給 AI。請回傳文字、數字、清單或簡單的物件，或什麼都不回傳。" };
      }
    }
    return { ok: true, result: text.slice(0, RESULT_LIMIT) };
  }

  // 即時通話. The rules are in shell/ai_call.py: it also has the form of the messages.
  async function call({ instructions, tools, onWords, onTool, onMicrophoneOff, greeting, words, languages, voice } = {}) {
    const { definitions, functions } = readTools(tools);
    let hungUp = false;
    let turns = [];   // all words of both sides: { who, text, done } for each turn
    const show = (now) => {
      turns = now;
      onWords?.(now);
    };
    let player = null;
    let item = null;   // the sentence of the AI that the next sound belongs to
    return live({
      use: "即時通話",
      path: "/api/ai/call",
      running: calling,
      settings: { instructions, tools: definitions, greeting, words, languages, voice },
      stoppedText: "即時通話結束了。",
      unusable: "call_failed",
      audio: { echoCancellation: true },   // without it, the AI hears its own voice and interrupts itself
      open: () => {
        stopSpeaking();   // two voices at the same time are hard to understand
        player = soundPlayer();
      },
      take: (message, tell) => {
        if (message.type === "words") show(message.turns);
        else if (message.type === "tool") onTool?.({ name: message.name, title: message.title, state: message.state, message: message.message });
        else if (message.type === "run_tool") {
          if (hungUp) return;
          runForCall(functions.get(message.name), message.values).then((answer) => tell({ type: "tool_result", id: message.id, ...answer }));
        } else if (message.type === "speaking") item = message.item;
        else if (message.type === "interrupted") player.drop().forEach((heard) => tell({ type: "heard", ...heard }));
      },
      hear: (sound) => player.play(item, sound),
      beforeStop: async (microphone) => {
        hungUp = true;
        player.close();
        microphone.off();
      },
      microphoneOff: () => onMicrophoneOff?.(),
      cutOff: () => {
        if (turns.some(({ done }) => !done)) show(turns.map((turn) => ({ ...turn, done: true })));   // no more words come
      },
      close: () => player?.close(),
    });
  }

  const stopCall = () => calling.forEach(({ stop }) => stop());

  // 即時口譯. The rules are in shell/ai_interpret.py: it also has the form of the messages.
  // The first stop() ends the microphone, and the last translation still plays. The second one is silent at once.
  async function interpret({ to, onText, onMicrophoneOff, sound, original } = {}) {
    let player = null;   // it stays null when the page turns the sound off
    let part = 0;   // each sound is an item of its own, so the player forgets it when it ended
    return live({
      use: "即時口譯",
      path: "/api/ai/interpret",
      running: interpreting,
      settings: { to, sound, original },
      stoppedText: "即時口譯停止了。",
      unusable: "interpret_failed",
      open: () => {
        stopSpeaking();   // the microphone would hear it, and it would be translated
        if (sound !== false) player = soundPlayer({ shortensSilence: true });
      },
      take: ({ type, text, original }) => {
        if (type === "words") onText?.({ text, original });
      },
      hear: (translated) => player?.play(part++, translated),
      beforeStop: (microphone) => microphone.end(),   // the last sound is also translated
      microphoneOff: () => onMicrophoneOff?.(),
      playRest: async () => player?.ended(),
      close: () => player?.close(),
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
    call,
    stopCall,
    interpret,
    stopInterpreting,
  };
})();
