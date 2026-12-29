// agent.ask of stage/agent.js, for tests/test_agent_ask_page.py: node agent_ask_page.js <stage/agent.js> <test>
// The browser and VCStage are fakes. A fake file says its size in pixels, and the fake canvas writes down what it draws.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");

const sent = [], canvases = [], opened = [];   // the body of each question, each canvas, and each file that the browser opened
let closed = 0;
let answer = { ok: true, status: 200, json: async () => ({ answer: "好" }) };

// How the content of a file starts, one sign for each byte
const START = { png: "\x89PNG\r\n\x1a\n", jpg: "\xff\xd8\xff\xe0", webp: "RIFF\x10\0\0\0WEBPVP8 ", heic: "\0\0\0\x18ftypheic", gif: "GIF89a" };
const file = (width, height, more = {}) => ({ type: "image/png", size: 100, starts: START.png, width, height,
  slice(from, to){ return { arrayBuffer: async () => Uint8Array.from(this.starts.slice(from, to), sign => sign.charCodeAt(0)).buffer }; }, ...more });
const jpeg = size => ({ mime_type: "image/jpeg", data: btoa(`jpeg-${size}`) });
const page = {
  Uint8Array,
  fetch: async (url, options) => {
    if (options) { assert.equal(url, "/api/agent/ask"); sent.push(options.body); } else assert.equal(url, "/api/agent/list");
    if (answer instanceof Error) throw answer;
    return answer;
  },
  createImageBitmap: async (one, options) => {
    if (!one.width) throw new Error("not an image");
    opened.push(options.imageOrientation);
    return { width: one.width, height: one.height, close() { closed += 1; } };
  },
  document: { createElement: tag => {
    assert.equal(tag, "canvas");
    const one = { drawn: [], getContext: () => ({
      set fillStyle(color){ one.color = color; }, fillRect(...area){ one.drawn.push(["fill", one.color, ...area]); },
      drawImage(_bitmap, ...area){ one.drawn.push(["image", ...area]); } }),
      toDataURL(type){ return `data:${type};base64,${btoa(`jpeg-${one.width}x${one.height}`)}`; } };
    canvases.push(one);
    return one;
  } },
};
vm.createContext(page);
const run = code => vm.runInContext(code, page);
run(fs.readFileSync(process.argv[2], "utf-8"));
const agent = run("agent");
const images = () => JSON.parse(sent.at(-1)).images;

const TOO_MANY = "一則訊息最多 3 張圖片。請拿掉幾張，再送一次。";
const WRONG_KIND = "這種圖片不能用。請另存成 JPG，再選一次。";
const TOO_LARGE = "圖片太大，一張最多 20 MB。請換一張小一點的。";
const BROKEN = "打不開這張圖片。請換一張，再試一次。";
async function refused(given, message){
  await assert.rejects(agent.ask("看", { agent: "店長", images: given }), error => {
    assert.deepEqual([error.code, error.message], ["bad_images", message]);
    return true;
  });
  assert.equal(sent.length, 0);
}

const tests = {
  async a_question_with_no_image_is_the_same_as_before(){
    for (const more of [{}, { images: undefined }, { images: null }, { images: [] }]) await agent.ask("嗨", { agent: "店長", ...more });
    assert.deepEqual(sent, Array(4).fill('{"question":"嗨","agent":"店長"}'));
    await agent.ask("嗨");
    assert.equal(sent[4], '{"question":"嗨"}');
  },

  async the_images_go_with_the_question_in_their_order(){
    const files = [file(800, 600), file(20, 10, { type: "image/jpeg", starts: START.jpg }), file(30, 10, { type: "", starts: START.webp })];
    assert.equal(await agent.ask("哪裡錯了？", { agent: "店長", images: files }), "好");
    assert.deepEqual(JSON.parse(sent[0]), { question: "哪裡錯了？", agent: "店長", images: [jpeg("800x600"), jpeg("20x10"), jpeg("30x10")] });
  },

  async the_list_of_a_file_field_is_a_list_too(){   // a FileList is no Array
    await agent.ask("看", { images: { length: 1, *[Symbol.iterator]() { yield file(5, 5); } } });
    assert.deepEqual(images(), [jpeg("5x5")]);
  },

  async an_image_can_go_with_no_question(){   // VCStage writes the usual text
    await agent.ask("", { agent: "店長", images: [file(5, 5)] });
    assert.equal(JSON.parse(sent[0]).question, "");
    assert.equal(images().length, 1);
  },

  async a_large_image_gets_smaller_and_a_small_one_does_not_grow(){
    for (const [width, height, want] of [[4000, 3000, "1600x1200"], [3000, 4000, "1200x1600"], [40, 30, "40x30"], [9000, 2, "1600x1"]]){
      await agent.ask("看", { images: [file(width, height)] });
      assert.deepEqual(images(), [jpeg(want)]);
    }
  },

  async it_is_drawn_on_white_with_the_direction_of_the_photo(){
    await agent.ask("看", { images: [file(3200, 1600)] });
    assert.deepEqual(opened, ["from-image"]);
    assert.deepEqual(canvases[0].drawn, [["fill", "#fff", 0, 0, 1600, 800], ["image", 0, 0, 1600, 800]]);
    assert.equal(closed, 1);
  },

  async with_a_fourth_image_nothing_goes(){
    await refused([1, 2, 3, 4].map(n => file(n, n)), TOO_MANY);
    assert.equal(opened.length, 0);
    await agent.ask("看", { images: [1, 2, 3].map(n => file(n, n)) });
    assert.equal(images().length, 3);
  },

  async with_one_bad_image_nothing_goes(){
    const good = file(5, 5);
    await refused([good, file(5, 5, { type: "", starts: START.heic })], WRONG_KIND);
    await refused([good, file(5, 5, { type: "image/jpeg", starts: START.heic })], WRONG_KIND);   // the content decides
    await refused([file(5, 5, { type: "image/gif", starts: START.gif }), good], WRONG_KIND);
    await refused([good, file(5, 5, { type: "application/pdf", starts: "%PDF-1.7" })], WRONG_KIND);
    await refused([good, file(0, 0)], BROKEN);
    await refused([good, file(5, 5, { starts: "" })], BROKEN);
    await refused([good, file(5, 5, { slice: () => ({ arrayBuffer: async () => { throw new Error("gone"); } }) })], BROKEN);
  },

  async a_file_can_have_20_mb_and_not_more(){
    const most = 20 * 1024 * 1024;
    await refused([file(5, 5, { size: most + 1 })], TOO_LARGE);
    await agent.ask("看", { images: [file(5, 5, { size: most })] });
    assert.equal(images().length, 1);
  },

  async what_is_no_list_of_files_does_not_go_away_in_silence(){
    for (const given of [file(5, 5), "a", [undefined], ["a.png"], 5]) await refused(given, BROKEN);
  },

  async a_canvas_that_gives_nothing_is_an_image_that_does_not_open(){
    const real = page.document.createElement;
    page.document.createElement = tag => ({ ...real(tag), toDataURL: () => "data:," });
    await refused([file(5, 5)], BROKEN);
    assert.equal(closed, 1);
  },

  async an_error_of_vcstage_comes_with_its_code_and_text(){
    answer = { ok: false, status: 400, json: async () => ({ error: "打不開", code: "bad_images" }) };
    await assert.rejects(agent.ask("看", { images: [file(5, 5)] }), { code: "bad_images", message: "打不開" });
  },

  async the_list_has_what_vcstage_gives(){
    const agents = [{ name: "北境王國", purpose: "守護北方", made_by_agent: true }];
    answer = { ok: true, status: 200, json: async () => ({ agents }) };
    assert.deepEqual(await agent.list(), agents);
    assert.equal(sent.length, 0);   // it asks no agent
  },

  async a_list_that_does_not_come_is_an_error_with_a_text_for_the_student(){
    answer = { ok: false, status: 403, json: async () => ({ error: "不是這台電腦", code: "not_this_computer" }) };
    await assert.rejects(agent.list(), { code: "not_this_computer", message: "不是這台電腦" });
    answer = { ok: false, status: 500, json: async () => { throw new Error("no JSON"); } };
    await assert.rejects(agent.list(), { code: "agent_error", message: "拿不到 agent 清單（HTTP 500）。" });
    answer = new TypeError("Failed to fetch");
    await assert.rejects(agent.list(), { code: "network", message: "連不到本機程式，請確認終端機裡的程式還在執行。" });
  },

  async the_page_can_use_each_name_but_agent(){   // a second const with the same name stops the program of the page
    const before = fs.readFileSync(process.argv[2], "utf-8");
    const names = [...before.matchAll(/^(?:const|let|var|class|(?:async )?function)\s+(\w+)/gm)].map(found => found[1]);
    assert.deepEqual(names, ["agent"]);
  },
};

tests[process.argv[3]]().catch(error => { console.error(error); process.exit(1); });
