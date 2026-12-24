// The fields of the 確認視窗, for tests/test_agent_form.py: node agent_form.js <shell/static/agent-window> <test>
// The browser is a fake that only keeps the elements.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const el = (tag, attributes = {}, ...children) => ({
  tag, children, value: attributes.value || "", ...attributes, setAttribute() {}, addEventListener() {}, focus() {},
  classList: { toggle() {} }, replaceChildren(...now) { this.children = now; } });
const all = one => typeof one === "string" ? [] : [one, ...one.children.flatMap(all)];
const text = one => typeof one === "string" ? one : one.children.map(text).join("");

const nodes = {}, sent = [];
const page = { el, console, WINDOWS: {}, PLAN: null, DO: "edit", name: "海盜店長", form: null, saved: false, MOCK: false,
  document: { getElementById: id => (nodes[id] ??= el("div")) },
  called: () => "「海盜店長」", button: (label, onclick) => el("button", { onclick }, label), sameInSpace: () => [],
  renameText: () => "", send: body => sent.push(body), askClose() {}, main: words => el("p", {}, words),
  show: (title, parts, buttons) => { page.shown = { title, parts, buttons }; } };
vm.createContext(page);
for (const file of ["form.js", "compare.js", "create.js", "edit.js", "review.js"])
  vm.runInContext(fs.readFileSync(path.join(process.argv[2], file), "utf-8"), page, { filename: file });

const TEXTS = { name: "海盜店長", purpose: "聊天", personality: "你是一位海盜。" };
const open = (window, plan) => {
  page.PLAN = { window, kind: "update", name: TEXTS.name, notes: [], ...plan };
  vm.runInContext(`WINDOWS.${window}.prepare(PLAN, {}); WINDOWS.${window}.open(null);`, page);
};
const words = () => page.shown.parts.map(text).join("\n");
const radios = () => page.shown.parts.flatMap(all).filter(one => one.type === "radio");
const press = label => page.shown.buttons.find(one => text(one) === label).onclick();
const plain = value => JSON.parse(JSON.stringify(value));   // an object of the other context

const tests = {
  edit_has_no_tools() {
    open("edit", { fields: TEXTS });
    assert.equal(radios().length, 0);
    assert.doesNotMatch(words(), /工具/);
    assert.equal(page.form.changed(), false);
    press("儲存");
    assert.deepEqual(plain(sent), [{ choice: "save", fields: TEXTS }]);
  },

  create_still_has_the_two_tools() {
    open("create", { kind: "make", space_id: 2, fields: {} });
    assert.deepEqual(plain(radios().map(one => [one.value, one.checked])), [["我的工具", true], ["vans-mcp 全部", false]]);
    assert.equal(page.form.fields().tools, "我的工具");
  },

  review_without_tools_sends_none() {
    open("review", { fields: TEXTS, before: { ...TEXTS, personality: "舊的" } });
    assert.equal(radios().length, 0);
    press("送出");
    assert.equal("fields" in sent[0], false);
  },

  review_can_choose_the_first_tools() {
    open("review", { fields: { ...TEXTS, tools: "vans-mcp 全部" }, before: { ...TEXTS, tools: "我的工具" } });
    assert.match(words(), /工具原來是：我的工具/);
    radios()[0].onchange();
    press("送出");
    assert.deepEqual(plain(sent[0].fields), { tools: "我的工具" });
  },

  two_versions_say_nothing_about_the_tools() {
    page.sides = [TEXTS, { ...TEXTS, personality: "兇的" }];
    assert.match(vm.runInContext(`sideBySide("專案", sides[0], "平台", sides[1])`, page).map(text).join("\n"), /名字和用途都一樣。$/);
  },
};

tests[process.argv[3]]();
