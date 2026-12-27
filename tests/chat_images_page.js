// The 圖片 in the chat on the right, for tests/test_chat_images_page.py: node chat_images_page.js <shell/static/js> <test>
// The browser and the server are fakes. A fake file says its size in pixels, and the fake canvas writes down what it draws.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const settle = () => new Promise(resolve => setTimeout(resolve, 5));
const boxes = {}, sent = [], canvases = [], openUrls = new Set();
const server = { features: ["login", "space", "agent_list", "tool_links", "images"], messages: [], reply: [{ delta: "好" }, { done: true }] };
let onDelete = async () => ({ ok: true });   // the answer of a delete
let hold = null;       // a promise: the browser reads no image before it
let nextUrl = 1;

const file = (width, height, more = {}) => ({ name: "a.png", type: "image/png", size: 100, width, height, ...more });
const element = id => ({
  id, innerHTML: "", textContent: "", hidden: false, disabled: false, dataset: {}, style: {}, scrollTop: 0, scrollHeight: 0, children: [], value: "",
  classList: { add() {}, remove() {}, toggle() {} }, contains: () => false, closest: () => null, querySelector: () => null, querySelectorAll: () => [],
  getBoundingClientRect: () => ({ top: 0, bottom: 0, left: 0, width: 0, height: 0 }), scrollIntoView() {}, before() {},
  addEventListener() {}, replaceChildren() {}, focus() { page.document.activeElement = this; }, click() { this.clicked = true; },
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
  addEventListener() {}, ResizeObserver: class { observe() {} },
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
      : url === "/api/session/open" ? { messages: server.messages }
      : url === "/api/chat/partner" ? { partner: null, agents: [] } : url === "/api/connection" ? { state: "ok" } : {};
    return { ok: true, status: 200, json: async () => data };
  },
};
page.window = page;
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
    await choose(file(3, 3), file(4, 4));
    assert.equal(pictures(tray()), 3);
    assert.ok(boxes["image-add"].disabled);
    await send("看");
    assert.deepEqual(sent[0].images, [jpeg("1x1"), jpeg("2x2"), jpeg("3x3")]);
    assert.ok(!boxes["image-add"].disabled);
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
    await send("你好");
    assert.ok(!("images" in sent[0]));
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
