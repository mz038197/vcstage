// The 圖片 in the chat on the right, for tests/test_chat_images_page.py: node chat_images_page.js <shell/static/js> <test>
// The browser and the server are fakes. A fake file says its size in pixels, and the fake canvas writes down what it draws.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const settle = () => new Promise(resolve => setTimeout(resolve, 5));
const boxes = {}, sent = [], canvases = [], openUrls = new Set();
const server = { features: ["login", "space", "agent_list", "tool_links", "images"], messages: [], notice: undefined, reply: [{ delta: "好" }, { done: true }] };
let onDelete = async () => ({ ok: true });   // the answer of a delete
let hold = null;       // a promise: the browser reads no image before it
let nextUrl = 1;

// How the content of a file starts, one sign for each byte
const START = { png: "\x89PNG\r\n\x1a\n", jpg: "\xff\xd8\xff\xe0", webp: "RIFF\x10\0\0\0WEBPVP8 ", heic: "\0\0\0\x18ftypheic", gif: "GIF89a", pdf: "%PDF-1.7", zeros: "\0".repeat(20) };
const file = (width, height, more = {}) => ({ name: "a.png", type: "image/png", size: 100, starts: START.png, width, height,
  slice(from, to){ return { arrayBuffer: async () => Uint8Array.from(this.starts.slice(from, to), sign => sign.charCodeAt(0)).buffer }; }, ...more });
const heic = (name = "IMG_1.HEIC", more = {}) => file(9, 9, { name, type: "", starts: START.heic, ...more });
const listeners = {};   // of the window
const element = id => ({
  id, innerHTML: "", textContent: "", hidden: false, disabled: false, dataset: {}, style: {}, scrollTop: 0, scrollHeight: 0, children: [], value: "",
  classList: { names: new Set(), add(name) { this.names.add(name); }, remove(name) { this.names.delete(name); }, contains(name) { return this.names.has(name); },
    toggle(name, on = !this.names.has(name)) { this.names[on ? "add" : "delete"](name); } }, contains: () => false, closest: () => null, querySelector: () => null, querySelectorAll: () => [],
  getBoundingClientRect: () => ({ top: 0, bottom: 0, left: 0, width: 0, height: 0 }), scrollIntoView() {}, before() {},
  listeners: {}, addEventListener(name, act) { this.listeners[name] = act; }, replaceChildren() {}, focus() { page.document.activeElement = this; }, click() { this.clicked = true; },
});
function canvas(){
  const one = { drawn: [], getContext: () => ({
    set fillStyle(color){ one.color = color; }, fillRect(...area){ one.drawn.push(["fill", one.color, ...area]); },
    drawImage(bitmap, ...area){ one.drawn.push(["image", bitmap.file.name, ...area]); } }),
    toDataURL(type){ one.type = type; return `data:${type};base64,${btoa(`jpeg-${one.width}x${one.height}`)}`; } };
  canvases.push(one);
  return one;
}
const page = {
  console, Date, setTimeout, clearTimeout, setInterval, clearInterval, URLSearchParams, AbortController, TextDecoderStream, atob, Blob, Uint8Array,
  URL: { createObjectURL: blob => { const url = `blob:${nextUrl++}`; openUrls.add(url); page.lastBlob = blob; return url; }, revokeObjectURL: url => openUrls.delete(url) },
  localStorage: { getItem: () => null, setItem() {} }, sessionStorage: { getItem: () => null, setItem() {}, removeItem() {} },
  addEventListener(name, act) { listeners[name] = act; }, ResizeObserver: class { observe() {} },
  createImageBitmap: async (one, options) => {
    if (hold) await hold;
    if (!one.width) throw new Error("not an image");
    return { file: one, options, width: one.width, height: one.height, close() { page.closed = true; } };
  },
  document: {
    hidden: false, body: element("body"), activeElement: null, addEventListener() {}, querySelectorAll: () => [], getAnimations: () => [],
    createElement: tag => tag === "canvas" ? canvas() : element(), getElementById: id => (boxes[id] ??= element(id)),
  },
  fetch: async (url, { body }) => {
    if (url === "/api/chat"){
      sent.push(JSON.parse(body));
      const text = server.reply.map(one => `data: ${JSON.stringify(one)}\n\n`).join("");
      return { ok: true, status: 200, body: new Blob([text]).stream() };
    }
    if (url === "/api/session/delete"){
      sent.push(JSON.parse(body));
      const data = await onDelete();
      return { ok: !data.error, status: data.error ? 500 : 200, json: async () => data };
    }
    const data = url === "/api/status" ? { mock: false, source: { id: "agent_builder", features: server.features, problem: null, closed: {}, install: null },
        logged_in: true, base_url: "http://p", email: "a@b.c", space_id: "2", app_id: "76", agent: "店長", partner: "ok", no_agent: false, list_error: null }
      : url === "/api/sessions" ? { sessions: [{ id: "s1", name: "舊的", updated: 1 }], current: "s1" }
      : url === "/api/session/open" ? { messages: server.messages, notice: server.notice }
      : url === "/api/chat/partner" ? { partner: null, agents: [] } : url === "/api/connection" ? { state: "ok" } : {};
    return { ok: true, status: 200, json: async () => data };
  },
};
page.window = page;
page.document.getElementById("image-drop").hidden = true;   // as in index.html
vm.createContext(page);
const html = fs.readFileSync(path.join(process.argv[2], "..", "index.html"), "utf-8");
for (const [, name] of html.matchAll(/<script src="\/static\/([^"]+)"/g)){   // in the order of the page
  let text = fs.readFileSync(path.join(process.argv[2], "..", name), "utf-8");
  if (name.endsWith("main.js")) text = text.replace(/^boot\(\);$/m, "");
  vm.runInContext(text, page, { filename: name });
}
const run = code => vm.runInContext(code, page);
page.checkStage = () => {};   // the stage is not a part of these tests
const start = async () => { run("wireDock()"); await run("loadStatus()"); await run("loadSessions(true)"); await settle(); };
const choose = async (...files) => { boxes["image-file"].files = files; boxes["image-file"].onchange(); await settle(); };
const send = async text => { boxes.dmsg.value = text; boxes.dsend.onclick(); await settle(); await settle(); };
const tray = () => boxes["image-tray"].innerHTML;
// An event of the browser. prevented: the browser does not do what it usually does.
const event = more => ({ prevented: false, preventDefault() { this.prevented = true; }, ...more });
const paste = async (text, ...files) => {
  const ev = event({ target: boxes.dmsg, clipboardData: { files, types: files.length ? ["Files"] : [], getData: kind => kind === "text/plain" ? text : "<b>html</b>" } });
  boxes.chatpane.listeners.paste(ev);
  await settle();
  return ev;
};
const CHAT_PANE = { inChat: true }, ELSEWHERE = {};   // where the mouse is
const drag = async (name, target, files, types = ["Files"]) => {
  boxes.chatpane.contains = one => !!one.inChat;
  const ev = event({ type: name, target, dataTransfer: { types, files, dropEffect: "copy" } });
  listeners[name](ev);
  await settle();
  return ev;
};
const pictures = html => (html.match(/<img /g) || []).length;
const jpeg = size => ({ mime_type: "image/jpeg", data: btoa(`jpeg-${size}`) });

const tests = {
  async an_image_goes_with_the_text_and_stays_in_the_chat(){
    await start();
    boxes["image-add"].onclick();
    assert.ok(boxes["image-file"].clicked);
    await choose(file(800, 600));
    assert.equal(pictures(tray()), 1);
    assert.equal(sent.length, 0);
    await send("這是什麼？");
    assert.equal(sent[0].message, "這是什麼？");
    assert.deepEqual(sent[0].images, [jpeg("800x600")]);
    assert.match(boxes.messages.innerHTML, /class="bubble"><span class="images"><img [^>]*src="blob:\d+"[^>]*><\/span>這是什麼？<\/div>/);
    assert.equal(pictures(tray()), 0);
    assert.equal(boxes["image-tray"].hidden, true);
  },

  async a_message_with_no_image_is_the_same_as_before(){
    await start();
    await send("你好");
    assert.deepEqual(Object.keys(sent[0]).sort(), ["after_stop", "app_id", "message", "reply_id"]);
    assert.match(boxes.messages.innerHTML, /<div class="bubble">你好<\/div>/);
  },

  async the_student_can_remove_an_image(){
    await start();
    await choose(file(10, 10));
    await choose(file(20, 20));
    const [first] = tray().match(/removeImage\(\d+\)/g);
    run(first);
    assert.equal(pictures(tray()), 1);
    assert.equal(page.document.activeElement, boxes.dmsg);
    await send("看這張");
    assert.deepEqual(sent[0].images, [jpeg("20x20")]);
  },

  async the_same_file_can_come_again_after_it_is_removed(){
    await start();
    boxes["image-file"].value = "C:\\fakepath\\a.png";
    await choose(file(10, 10));
    assert.equal(boxes["image-file"].value, "");   // else the browser tells nothing
  },

  // ---------- shrink-image.js
  async a_large_image_gets_smaller_and_a_small_one_does_not_grow(){
    await start();
    for (const [width, height, want] of [[4000, 3000, "1600x1200"], [3000, 4000, "1200x1600"], [1600, 900, "1600x900"], [40, 30, "40x30"], [9000, 2, "1600x1"]])
      assert.deepEqual({ ...await page.shrinkImage(file(width, height)) }, jpeg(want));
  },

  async it_is_a_jpeg_on_white_with_the_direction_of_the_photo(){
    await start();
    let asked;
    const real = page.createImageBitmap;
    page.createImageBitmap = async (one, options) => { asked = options; return real(one, options); };
    await page.shrinkImage(file(3200, 1600));
    assert.equal(asked.imageOrientation, "from-image");
    assert.deepEqual(canvases[0].drawn, [["fill", "#fff", 0, 0, 1600, 800], ["image", "a.png", 0, 0, 1600, 800]]);
    assert.equal(canvases[0].type, "image/jpeg");
    assert.ok(page.closed);
  },

  async a_file_that_does_not_open_is_not_added_and_the_chat_says_so(){
    await start();
    await choose(file(0, 0));
    assert.equal(pictures(tray()), 0);
    assert.match(tray(), /打不開/);
    await choose(file(10, 10));
    assert.doesNotMatch(tray(), /打不開/);
  },

  async a_canvas_that_gives_nothing_is_a_file_that_does_not_open(){
    await start();
    page.document.createElement = () => ({ ...canvas(), toDataURL: () => "data:," });
    await choose(file(10, 10));
    assert.equal(pictures(tray()), 0);
    assert.match(tray(), /打不開/);
  },

  async nothing_is_sent_while_an_image_is_on_its_way(){
    await start();
    let go;
    hold = new Promise(resolve => { go = resolve; });
    await choose(file(10, 10));
    assert.ok(boxes.dsend.disabled);
    await send("快一點");
    assert.equal(sent.length, 0);
    assert.equal(boxes.dmsg.value, "快一點");
    go();
    await settle();
    assert.ok(!boxes.dsend.disabled);
    await send("快一點");
    assert.equal(sent[0].images.length, 1);
  },

  async there_is_no_place_for_a_fourth_image(){
    await start();
    await choose(file(1, 1), file(2, 2));
    assert.ok(!boxes["image-add"].disabled);
    assert.doesNotMatch(boxes["image-add"].title, /最多/);
    await choose(file(3, 3), file(4, 4));
    assert.equal(pictures(tray()), 3);
    assert.match(boxes["image-add"].title, /最多 3 張/);
    assert.ok(boxes["image-add"].disabled);
    await send("看");
    assert.deepEqual(sent[0].images, [jpeg("1x1"), jpeg("2x2"), jpeg("3x3")]);
    assert.ok(!boxes["image-add"].disabled);
  },

  async files_over_three_stay_out_and_the_chat_says_so(){
    await start();
    await choose(file(1, 1), file(2, 2), file(3, 3));
    assert.doesNotMatch(tray(), /role="status"/);
    run("removeImage(2)");
    await choose(file(4, 4), file(5, 5), file(6, 6));
    assert.equal(pictures(tray()), 3);
    assert.match(tray(), /一則訊息最多 3 張圖片，其他的沒有放進去。/);
    run("removeImage(0)");
    assert.doesNotMatch(tray(), /沒有放進去/);
    await send("看");
    assert.deepEqual(sent[0].images, [jpeg("2x2"), jpeg("4x4")]);
  },

  // ---------- paste
  async a_pasted_screenshot_is_an_image(){
    await start();
    assert.ok((await paste("", file(7, 7))).prevented);
    assert.equal(pictures(tray()), 1);
  },

  async pasted_text_is_text_also_with_a_picture_of_it(){   // Word and Excel give both
    await start();
    assert.ok(!(await paste("你好")).prevented);
    assert.ok(!(await paste("你好", file(7, 7))).prevented);
    assert.equal(pictures(tray()), 0);
    assert.ok((await paste(" \r\n", file(7, 7))).prevented);   // only an image, out of Word
    assert.equal(pictures(tray()), 1);
  },

  // ---------- drag
  async an_image_can_be_dropped_on_the_chat(){
    await start();
    const over = await drag("dragover", CHAT_PANE, []);
    assert.ok(over.prevented);
    assert.equal(over.dataTransfer.dropEffect, "copy");
    assert.equal(boxes["image-drop"].hidden, false);
    assert.ok((await drag("drop", CHAT_PANE, [file(7, 7), file(8, 8)])).prevented);
    assert.equal(boxes["image-drop"].hidden, true);
    assert.equal(pictures(tray()), 2);
    assert.equal(page.document.activeElement, boxes.dmsg);   // the text comes next
  },

  async the_browser_does_not_open_an_image_beside_the_chat(){
    await start();
    const over = await drag("dragover", ELSEWHERE, []);
    assert.ok(over.prevented);
    assert.equal(over.dataTransfer.dropEffect, "none");
    assert.equal(boxes["image-drop"].hidden, false);   // the student sees where it can go
    assert.ok((await drag("drop", ELSEWHERE, [file(7, 7)])).prevented);
    assert.equal(pictures(tray()), 0);
  },

  async a_drag_of_text_or_a_link_is_the_same_as_before(){
    await start();
    for (const types of [["text/plain"], ["text/uri-list", "text/html"]])
      for (const name of ["dragenter", "dragover", "drop"]) assert.ok(!(await drag(name, CHAT_PANE, [], types)).prevented);
    assert.equal(boxes["image-drop"].hidden, true);
  },

  async a_small_picture_in_the_box_cannot_be_dragged(){   // the browser gives it as a file: a drop makes a second one
    await start();
    await choose(file(7, 7));
    assert.match(tray(), /<img draggable="false"/);
  },

  async the_place_to_drop_goes_away_when_the_drag_leaves(){
    await start();
    await drag("dragover", CHAT_PANE, []);
    await new Promise(resolve => setTimeout(resolve, 900));
    assert.equal(boxes["image-drop"].hidden, true);
  },

  async a_drag_over_the_page_of_the_student_only_shows_the_place(){
    await start();
    const pageOfStudent = element("page");
    page.document.getElementById("stage").contentDocument = pageOfStudent;
    run("noteDragOfStage()");
    const ev = event({ target: ELSEWHERE, dataTransfer: { types: ["Files"], files: [], dropEffect: "move" } });
    pageOfStudent.listeners.dragover(ev);
    assert.equal(boxes["image-drop"].hidden, false);
    assert.ok(!ev.prevented);
    assert.equal(ev.dataTransfer.dropEffect, "move");
    assert.deepEqual(Object.keys(pageOfStudent.listeners), ["dragover"]);
  },

  // ---------- a file that cannot be used
  async a_wrong_kind_of_file_says_save_it_as_jpg(){
    await start();
    for (const one of [heic(), heic("a.jpg", { type: "image/jpeg" }), file(5, 5, { name: "a.gif", type: "image/gif", starts: START.gif }),
                       file(0, 0, { name: "a.pdf", type: "application/pdf", starts: START.pdf })]){
      await choose(one);
      assert.equal(pictures(tray()), 0, one.name);
      assert.ok(tray().includes(`「${one.name}」的格式不能用。請另存成 JPG，再放一次。`), tray());
    }
  },

  async the_content_decides_and_not_the_name(){
    await start();
    await choose(file(1, 1, { name: "a", type: "", starts: START.jpg }), file(2, 2, { name: "a.heic", type: "image/heic", starts: START.webp }));
    assert.equal(pictures(tray()), 2);
    assert.doesNotMatch(tray(), /role="status"/);
  },

  async a_broken_jpg_does_not_open(){
    await start();
    await choose(file(0, 0, { name: "壞.jpg", type: "image/jpeg", starts: START.zeros }), file(0, 0, { name: "空.png", size: 0, starts: "" }));
    assert.match(tray(), /「壞\.jpg」等 2 個檔案打不開。請換一張，再試一次。/);
    await choose(file(1, 1, { name: "folder", type: "", slice: () => ({ arrayBuffer: async () => { throw new Error("a folder"); } }) }));
    assert.match(tray(), /「folder」打不開/);
  },

  async a_file_can_have_20_mb_and_not_more(){
    await start();
    const most = 20 * 1024 * 1024;
    await choose(file(1, 1, { size: most }), file(2, 2, { name: "大.png", size: most + 1 }));
    assert.equal(pictures(tray()), 1);
    assert.match(tray(), /「大\.png」太大，一張最多 20 MB。請換一張小一點的。/);
  },

  async bad_files_do_not_stop_the_good_ones(){
    await start();
    await choose(heic("<b>.heic"), file(1, 1), file(0, 0, { name: "壞.png" }), file(2, 2), file(3, 3, { name: "大.png", size: 1e9 }), heic("2.heic"), file(3, 3), file(4, 4));
    const shown = tray();
    assert.equal(pictures(shown), 3);
    for (const text of ["「&lt;b&gt;.heic」等 2 個檔案的格式不能用", "「壞.png」打不開", "「大.png」太大", "其他的沒有放進去"]) assert.ok(shown.includes(text), text);
    await send("看");
    assert.deepEqual(sent[0].images, [jpeg("1x1"), jpeg("2x2"), jpeg("3x3")]);
    assert.doesNotMatch(tray(), /role="status"/);
  },

  async a_file_added_soon_after_a_bad_one_does_not_hide_the_reason(){
    await start();
    boxes["image-file"].files = [heic()];
    boxes["image-file"].onchange();
    await choose(file(1, 1));
    assert.equal(pictures(tray()), 1);
    assert.match(tray(), /IMG_1\.HEIC/);
  },

  // ---------- a message with no text
  async an_image_with_no_text_goes_with_the_usual_text(){
    await start();
    await choose(file(1, 1), file(2, 2));
    await send("  ");
    assert.equal(sent[0].message, "請看這張圖片。");
    assert.equal(sent[0].images.length, 2);
    assert.match(boxes.messages.innerHTML, /<\/span>請看這張圖片。<\/div>/);
  },

  async with_no_text_and_no_image_nothing_goes(){
    await start();
    await send("  ");
    assert.equal(sent.length, 0);
    await choose(file(1, 1));
    server.features = ["agent_list"];   // a source without images: the one in the box is not on the screen
    await run("loadStatus()");
    await send("");
    assert.equal(sent.length, 0);
  },

  async when_nobody_got_it_the_usual_text_does_not_come_into_the_box(){
    server.reply = [{ error: "你在另一個分頁換人了。", code: "partner_changed" }];
    await start();
    await choose(file(5, 5));
    await send("");
    assert.equal(sent.length, 1);
    assert.equal(boxes.dmsg.value, "");
    assert.equal(pictures(tray()), 1);
  },

  // ---------- the next message
  async the_student_can_add_images_during_a_reply_but_not_send_them(){
    await start();
    let end;
    page.streamChat = (body, on) => { sent.push(JSON.parse(JSON.stringify(body))); return new Promise(resolve => { end = () => { on({ delta: "好" }); resolve(); }; }); };
    await send("第一則");
    await paste("", file(5, 5));
    boxes.dmsg.value = "下一則";
    assert.equal(boxes["image-add"].disabled, false);
    boxes.dmsg.onkeydown({ key: "Enter" });
    await settle();
    assert.equal(sent.length, 1);
    run("stopChat()");   // the next message stays, also after 停止
    end();
    await settle(); await settle();
    assert.equal(pictures(tray()), 1);
    await send("下一則");
    assert.deepEqual(sent[1].images, [jpeg("5x5")]);
  },

  async a_new_chat_and_another_agent_keep_the_text_and_the_images(){
    await start();
    await choose(file(5, 5));
    boxes.dmsg.value = "等一下";
    await run("newChat()");
    await run(`talkTo({ app_id: "77", name: "廚師" })`);
    await run("loadSessions(true)");
    assert.equal(boxes.dmsg.value, "等一下");
    assert.equal(pictures(tray()), 1);
  },

  // ---------- the 對話記錄
  async an_opened_session_shows_its_images(){
    server.messages = [{ role: "user", text: "這兩張", images: [jpeg("1x1"), null] }, { role: "agent", text: "好" }, { role: "user", text: "", images: [null] }];
    await start();
    const shown = boxes.messages.innerHTML;
    assert.equal(pictures(shown), 1);
    assert.equal(shown.match(/［圖片］<\/span>/g).length, 2);
    assert.ok(shown.includes("這兩張</div>") && shown.includes(">好<"));
    assert.equal(page.lastBlob.type, "image/jpeg");
    assert.equal(await page.lastBlob.text(), "jpeg-1x1");
  },

  async an_image_that_the_browser_cannot_show_becomes_the_word(){
    server.messages = [{ role: "user", text: "這張", images: [jpeg("1x1")] }];
    await start();
    assert.match(boxes.messages.innerHTML, /onerror="[^"]*［圖片］/);
  },

  async the_browser_forgets_the_images_of_another_chat(){
    server.messages = [{ role: "user", text: "這張", images: [jpeg("1x1")] }];
    await start();
    run("syncChatLog()");
    assert.equal(openUrls.size, 1);
    await choose(file(5, 5));
    await run("newChat()");
    assert.equal(openUrls.size, 1);   // only the one in the message box
    assert.equal(pictures(tray()), 1);
  },

  async a_stopped_message_keeps_its_image(){
    await start();
    await choose(file(5, 5));
    page.streamChat = () => { run("stopChat()"); return Promise.resolve(); };
    await send("看");
    assert.match(boxes.messages.innerHTML, /<img [^>]*>.*看<\/div>.*（已停止）/s);
  },

  async when_nobody_got_the_message_the_image_comes_back_too(){
    server.reply = [{ error: "你在另一個分頁換人了。", code: "partner_changed" }];
    await start();
    await choose(file(5, 5));
    await send("看");
    assert.equal(boxes.dmsg.value, "看");
    assert.equal(pictures(tray()), 1);
  },

  // ---------- a message that failed (VC-697)
  async a_refused_message_goes_back_into_the_box_and_the_reason_stays(){
    server.messages = [{ role: "user", text: "第一則" }, { role: "agent", text: "好" }];
    server.reply = [{ error: "看不懂圖片。", code: "agent", goes_back: true, details: { step: "聊天", status: null, error_type: "X", platform_says: "" } }];
    await start();
    await choose(file(5, 5), file(6, 6));
    await send("看");
    assert.equal(boxes.dmsg.value, "看");
    assert.equal(pictures(tray()), 2);
    const shown = boxes.messages.innerHTML;
    assert.match(shown, /第一則.*看不懂圖片。/s);
    assert.ok(shown.includes("詳細內容") && !/>看</.test(shown) && pictures(shown) === 0);
    server.reply = [{ delta: "好" }, { done: true }];
    await send(boxes.dmsg.value);
    assert.deepEqual(sent[1].images, [jpeg("5x5"), jpeg("6x6")]);
    assert.ok(!sent[1].after_stop && !("old_images" in sent[1]));
    assert.equal(boxes.dmsg.value, "");
    assert.equal(pictures(tray()), 0);
  },

  async only_what_the_student_wrote_goes_back(){
    server.reply = [{ error: "看不懂圖片。", code: "agent", goes_back: true }];
    await start();
    await choose(file(5, 5));
    await send("");
    assert.equal(boxes.dmsg.value, "");
    assert.equal(pictures(tray()), 1);
  },

  async what_the_student_added_during_the_reply_stays_too(){
    await start();
    await choose(file(1, 1), file(2, 2));
    let end;
    page.streamChat = (body, on) => new Promise(resolve => { end = () => { on({ error: "看不懂圖片。", code: "agent", goes_back: true }); resolve(); }; });
    await send("舊的");
    await choose(file(3, 3), file(4, 4));
    boxes.dmsg.value = "新的";
    end();
    await settle(); await settle();
    assert.equal(boxes.dmsg.value, "舊的 新的");
    assert.equal(pictures(tray()), 4);
    assert.match(tray(), /請先拿掉幾張/);
    assert.ok(boxes.dsend.disabled);
    await send("舊的 新的");
    assert.equal(sent.length, 0);
    run("removeImage(1)");
    assert.ok(!boxes.dsend.disabled);
    page.streamChat = async body => { sent.push(JSON.parse(JSON.stringify(body))); };
    await send("舊的 新的");
    assert.deepEqual(sent[0].images, [jpeg("1x1"), jpeg("3x3"), jpeg("4x4")]);
  },

  async the_server_decides_when_it_says_so(){
    await start();
    server.reply = [{ error: "結束了。", code: "agent", goes_back: false }];   // PEAS kept the message
    await choose(file(5, 5));
    await send("看");
    assert.equal(boxes.dmsg.value, "");
    assert.equal(pictures(tray()), 0);
    assert.equal(pictures(boxes.messages.innerHTML), 1);
    server.reply = [{ error: "請按「新對話」。", code: "agent", goes_back: true }];
    await send("只有字");
    assert.equal(boxes.dmsg.value, "只有字");
  },

  async without_a_word_of_the_server_only_an_answer_or_a_tool_keeps_the_message(){
    const error = { error: "還沒登入。", code: "config" };
    for (const [before, back] of [[[], true], [[{ activity: "thinking" }], true], [[{ delta: "開頭" }], false],
                                  [[{ activity: "tool", tool: "search" }, { activity: "thinking" }], false]]){
      server.reply = [...before, error];
      await start();
      run("IMAGES = []; CHAT.length = 0");
      await choose(file(5, 5));
      await send("看");
      assert.equal(boxes.dmsg.value, back ? "看" : "", JSON.stringify(before));
      assert.equal(pictures(tray()), back ? 1 : 0);
      assert.equal(pictures(boxes.messages.innerHTML), back ? 0 : 1);
    }
  },

  async when_the_local_program_is_gone_all_goes_back(){
    await start();
    await choose(file(5, 5));
    const real = page.fetch;
    page.fetch = async (url, ...more) => { if (url === "/api/chat") throw new TypeError("failed"); return real(url, ...more); };
    await send("看");
    assert.equal(boxes.dmsg.value, "看");
    assert.match(boxes.messages.innerHTML, /連不到本機程式/);
  },

  async a_failed_message_with_no_image_stays_as_before(){
    await start();
    server.reply = [{ error: "agent 沒有回答完。", code: "agent" }];
    await send("你好");
    assert.equal(boxes.dmsg.value, "");
    assert.match(boxes.messages.innerHTML, /<div class="bubble">你好<\/div>.*沒有回答完/s);
  },

  async an_answer_without_words_is_no_failure(){   // the agent has the message
    await start();
    server.reply = [{ done: true }];
    await choose(file(5, 5));
    await send("看");
    assert.equal(boxes.dmsg.value, "");
    assert.match(boxes.messages.innerHTML, /<img .*沒有回覆文字/s);
  },

  async a_stopped_message_does_not_go_back(){
    await start();
    await choose(file(5, 5));
    page.streamChat = (body, on) => { run("stopChat()"); on({ error: "x", code: "agent", goes_back: true }); return Promise.resolve(); };
    await send("看");
    assert.equal(boxes.dmsg.value, "");
    assert.equal(pictures(tray()), 0);
  },

  async the_server_hears_of_older_images(){
    server.messages = [{ role: "user", text: "這張", images: [null] }, { role: "agent", text: "好" }];
    await start();
    await send("你好");
    assert.equal(sent[0].old_images, true);
    await run("newChat()");
    await send("你好");
    assert.ok(!("old_images" in sent[1]));
  },

  async an_opened_session_says_that_the_refused_message_goes_away(){
    server.messages = [{ role: "user", text: "看", images: [jpeg("1x1")] }];
    server.notice = "它會從對話裡拿掉。";
    await start();
    assert.match(boxes.messages.innerHTML, /看<\/div><div class="note">它會從對話裡拿掉。<\/div>$/);
    await send("你好");
    assert.doesNotMatch(boxes.messages.innerHTML, /它會從對話裡拿掉/);
    assert.match(boxes.messages.innerHTML, /^<div class="bubble">你好<\/div>/);
    assert.ok(!("old_images" in sent[0]));
  },

  async the_refused_message_also_goes_away_when_the_new_one_is_refused(){
    server.messages = [{ role: "user", text: "舊圖", images: [jpeg("1x1")] }];
    server.notice = "它會從對話裡拿掉。";
    await start();
    server.reply = [{ error: "還沒登入。", code: "config" }];
    await send("你好");
    assert.match(boxes.messages.innerHTML, /舊圖.*它會從對話裡拿掉/s);
    server.reply = [{ error: "看不懂圖片。", code: "agent", goes_back: true, refused_gone: true }];
    await choose(file(5, 5));
    await send("看");
    assert.doesNotMatch(boxes.messages.innerHTML, /舊圖|它會從對話裡拿掉/);
    assert.equal(pictures(tray()), 1);
  },

  async a_tool_with_no_text_shows_that_the_refused_message_is_gone(){
    server.messages = [{ role: "user", text: "舊圖", images: [jpeg("1x1")] }];
    server.notice = "它會從對話裡拿掉。";
    await start();
    server.reply = [{ activity: "tool", tool: "search" }, { done: true }];
    await send("你好");
    assert.doesNotMatch(boxes.messages.innerHTML, /舊圖|它會從對話裡拿掉/);
  },

  async an_image_that_only_the_screen_has_is_no_old_one(){   // PEAS did not keep the message
    await start();
    server.reply = [{ delta: "開頭" }, { error: "斷了。", code: "agent", goes_back: false, not_kept: true }];
    await choose(file(5, 5));
    await send("看");
    await send("你好");
    assert.ok(!("old_images" in sent[1]));
    server.reply = [{ delta: "開頭" }, { error: "斷了。", code: "agent", goes_back: false }];
    await choose(file(5, 5));
    await send("看");
    await send("你好");
    assert.equal(sent[3].old_images, true);
  },

  // ---------- 刪除 (VC-696)
  async after_a_delete_the_chat_says_when_an_image_can_still_be_there(){
    server.messages = [{ role: "user", text: "另一個對話" }];
    onDelete = async () => ({ ok: true, notice: "圖片可能還在 <那裡>。" });
    await start();
    boxes.delchat.onclick();
    assert.equal(sent.length, 0);
    boxes.delchat.onclick();
    await settle();
    assert.deepEqual(sent, [{ session_id: "s1" }]);
    assert.match(boxes.messages.innerHTML, /另一個對話<\/div><div class="note">圖片可能還在 &lt;那裡&gt;。<\/div>$/);
    await run("newChat()");
    assert.doesNotMatch(boxes.messages.innerHTML, /可能還在/);
  },

  async the_agent_still_hears_of_a_stop_when_that_line_is_below_it(){
    server.messages = [{ role: "user", text: "停止的問題" }];
    onDelete = async () => ({ ok: true, notice: "圖片可能還在。" });
    await start();
    boxes.delchat.onclick(); boxes.delchat.onclick();
    await settle();
    await send("下一則");
    assert.equal(sent[1].after_stop, true);
  },

  async a_delete_with_nothing_to_say_says_nothing(){
    await start();
    boxes.delchat.onclick(); boxes.delchat.onclick();
    await settle();
    assert.equal(sent.length, 1);
    assert.doesNotMatch(boxes.messages.innerHTML, /class="note"|error/);
  },

  async nobody_can_write_into_a_session_while_it_is_deleted(){
    await start();
    let go;
    onDelete = () => new Promise(resolve => { go = resolve; });
    boxes.delchat.onclick(); boxes.delchat.onclick();
    await settle();
    assert.equal(boxes.delchat.textContent, "刪除中…");
    assert.ok(boxes.delchat.disabled && boxes.dsend.disabled && boxes.sesspick.disabled);
    await send("等一下");
    boxes.delchat.onclick();
    assert.equal(sent.length, 1);
    go({ error: "平台出錯了。" });
    await settle();
    assert.match(boxes.messages.innerHTML, /平台出錯了。/);
    assert.equal(boxes.delchat.textContent, "刪除");
    assert.ok(!boxes.delchat.disabled && !boxes.dsend.disabled);
  },

  // ---------- who gets no image
  async a_source_that_takes_no_image_has_no_button(){
    await start();
    assert.equal(boxes["image-add"].hidden, false);
    await choose(file(5, 5));
    server.features = ["agent_list"];
    await run("loadStatus()");
    await run("loadSessions(true)");
    assert.equal(boxes["image-add"].hidden, true);
    assert.equal(boxes["image-tray"].hidden, true);
    assert.ok(!(await paste("", file(6, 6))).prevented);
    await drag("dragover", CHAT_PANE, []);
    assert.equal(boxes["image-drop"].hidden, true);
    assert.ok((await drag("drop", CHAT_PANE, [file(7, 7)])).prevented);   // and the browser does not open it
    assert.equal(boxes["image-tray"].hidden, true);
    await send("你好");
    assert.ok(!("images" in sent[0]));
  },

  async when_nobody_can_write_no_image_comes_in(){
    await start();
    for (const why of [`document.body.classList.add("needs-login")`, `document.body.classList.remove("needs-login"); PARTNER_GONE = true; syncSessions()`]){
      run(why);
      assert.ok((await drag("drop", CHAT_PANE, [file(7, 7)])).prevented);
      await paste("", file(7, 7));
      assert.equal(pictures(tray()), 0);
    }
  },

  async the_settings_test_sends_no_image(){
    await start();
    await choose(file(5, 5));
    page.refreshSettings = async () => {};   // the rest of the 連線設定
    await run("doTest()");
    assert.equal(sent[0].test, true);
    assert.ok(!("images" in sent[0]));
  },
};

let done = false;
process.on("exit", code => { if (!done && code === 0) process.exitCode = 1; });   // a promise that never settles
tests[process.argv[3]]().then(() => { done = true; process.exit(0); }, error => { console.error(error); process.exit(1); });
