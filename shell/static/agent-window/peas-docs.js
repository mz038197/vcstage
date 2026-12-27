// The 參考資料 of a PEAS agent (shell/peas_docs_window.py, docs/adr/0020): the files that the agent searches before it answers.
// All agents have the same ones. 加檔案 and 刪除 count at once (shell/peas_docs_change.py), so this is no change for 儲存.
// The window can make a new element while VCStage still checks a file. So what happens now is here, and not in one element.
const ABOUT_DOCS = "檔案會進 git，內容會送到模型。不要放個人資料。";
const DOCS = {busy: "", said: null, draw: () => {}};   // busy: what runs now. said: how the last one ended {text, bad}

function makePeasDocs(docs){
  const element = el("div", {class: "part"});
  let locked = false;

  function draw(){
    const off = locked || !!DOCS.busy;
    const small = (label, run, look = "ghost", more = {}) => {
      const made = el("button", {class: `save ${look} small`, type: "button", onclick: run, ...more}, label);
      made.disabled = off;
      return made;
    };
    const row = one => el("li", {}, el("span", {}, one.name, ...(one.reason ? [el("small", {class: "broken"}, ` 不能用：${one.reason}`)] : [])),
      small("刪除", () => askDelete(one.name), "ghost del", {"aria-label": `刪除 ${one.name}`}));
    const said = DOCS.busy ? el("p", {}, DOCS.busy) : DOCS.said && el("p", {class: DOCS.said.bad ? "broken" : ""}, DOCS.said.text);
    element.replaceChildren(el("h2", {}, "參考資料"), ...(docs.note ? [el("p", {}, docs.note)] : []),
      ...(docs.files.length ? [el("ul", {class: "docs"}, ...docs.files.map(row))] : []),
      el("div", {class: "adddoc"}, small("加檔案", choose), el("small", {}, ABOUT_DOCS)),
      el("div", {class: "docsaid", role: "status"}, ...(said ? [said] : [])));
  }

  const chooser = el("input", {type: "file", accept: docs.add.kinds.join(","), onchange: () => {
    const file = chooser.files[0];
    chooser.value = "";   // the same file again is a new choice
    if (file) addDoc(file, docs.add);
  }});
  const choose = () => chooser.click();

  DOCS.draw = newer => { if (newer) docs = newer; draw(); };
  draw();
  return {element, lock(on){ locked = on; draw(); }};
}

// send: gives the answer of VCStage. The answer has the files of now, also after a failure.
async function changeDocs(busy, send){
  if (DOCS.busy) return {ok: false};
  Object.assign(DOCS, {busy, said: null});
  DOCS.draw();
  const answer = await send();
  DOCS.busy = "";
  if (answer.code !== "same_name") DOCS.said = {text: answer.message, bad: !answer.ok};
  if (answer.docs) PLAN.agent.docs = answer.docs;
  DOCS.draw(answer.docs);
  return answer;
}

async function addDoc(file, {most_bytes, too_large}, replace = false){
  const answer = await changeDocs(`正在檢查「${file.name}」…`, async () => {
    if (file.size > most_bytes) return {ok: false, message: `「${file.name}」不能用：${too_large}。`};
    const address = "/window/docs/add?" + new URLSearchParams({name: file.name, ...(replace ? {replace: "true"} : {})});
    try {
      const answer = await fetch(address, {method: "POST", body: file});
      return await answer.json();
    } catch(e){   // VCStage does not run, or the file went away
      return {...noAnswer(), message: `讀不到「${file.name}」，或 VCStage 沒有回答。請確認檔案還在、終端機裡的程式還在執行，再加一次。`};
    }
  });
  if (answer.code !== "same_name") return;
  if (working || asking){   // 儲存 runs, or another question is open. The student must not lose it
    DOCS.said = {text: `已經有「${file.name}」，還沒有換掉。請再加一次。`, bad: true};
    return DOCS.draw();
  }
  confirmDocs(answer.message, "換掉", () => addDoc(file, {most_bytes, too_large}, true));
}

const askDelete = name => confirmDocs(`要刪除「${name}」嗎？每個 agent 都不能再用它。`, "刪除",
  () => changeDocs(`正在刪除「${name}」…`, () => ask("POST", "/window/docs/delete", {name})));

// The window comes back as it was, with the changes that are not saved.
function confirmDocs(question, yes, run){
  asking = true;
  const back = button("取消", goBack);
  show(question, [], [back, button(yes, () => { goBack(); run(); }, "danger")], {focus: back, role: "alertdialog"});
}
