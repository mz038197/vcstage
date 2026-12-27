// The 參考資料 of a PEAS agent (shell/peas_docs_window.py, docs/adr/0020): the files that the agent searches before it answers.
// All agents have the same ones. In SETTINGS of agent.js it has only an element: it is nothing that 儲存 sends.
function makePeasDocs({files, note}){
  const row = one => el("li", {}, el("span", {}, one.name, ...(one.reason ? [el("small", {class: "broken"}, ` 不能用：${one.reason}`)] : [])));
  return {element: el("div", {class: "part"}, el("h2", {}, "參考資料"),
    ...(note ? [el("p", {}, note)] : []), ...(files.length ? [el("ul", {class: "docs"}, ...files.map(row))] : []))};
}
