// 工具連線 on the 我的工具 page (shell/static/tools/connection.js), for tests/test_my_tools_connection.py:
// node tools_connection_page.js <shell/static>, with a list of /api/connection answers on stdin. It prints what the student
// sees after each one. The browser and the server are fakes.
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const answers = JSON.parse(fs.readFileSync(0, "utf-8")), boxes = {};
const box = () => ({ hidden: true, textContent: "", dataset: {}, replaceChildren(...all){ this.textContent = all.map(one => one.textContent).join(""); } });
let ask;                      // what the page does every two seconds
const page = {
  document: { hidden: false, body: {}, addEventListener() {}, getElementById: id => boxes[id] ??= box() },
  setInterval: run => { ask = run; },
  el: (tag, given, ...children) => ({ textContent: children.map(one => one.textContent ?? one).join("") }),
  getJSON: async () => ({ ok: true, data: answers[0] }),
};
vm.createContext(page);
vm.runInContext(fs.readFileSync(path.join(process.argv[2], "tools", "connection.js"), "utf-8"), page);

const inRow = ["connection-state", "connection-test", "connection-why"], below = ["connection-problem", "connection-checks"];
const shown = ids => ids.filter(id => boxes[id] && !boxes[id].hidden).map(id => boxes[id].textContent);
(async () => {
  const seen = [];
  while (answers.length){
    await ask();
    seen.push([...(boxes.connection.hidden ? [] : shown(inRow)), ...shown(below)].join(" "));
    answers.shift();
  }
  console.log(JSON.stringify(seen));
})();
