// 「這個網頁需要…」 on the right, after a page asked an agent that cannot answer (docs/design/make-agent.md, section 10.4).
// The chat and the 連線設定 both show it, and the stage never does. The backend keeps the newest one (shell/page_hint.py).
// The name comes from the page, so all of it is text: use el(), never innerHTML.

let PAGE_HINT = null;        // what shows now, or null
let PAGE_HINT_SEEN = null;   // the number of the last hint. null: not read yet, 0: there was none
let PAGE_HINT_READ = 0;      // only the newest read may show its answer

// afterWork: the 確認視窗 changed an agent. Then the platform can say that the same agent works again.
async function loadPageHint(afterWork = false){
  if (LOCAL_URL) return;
  const read = ++PAGE_HINT_READ;
  const r = await getJSON("/api/project-agents" + (afterWork && PAGE_HINT && PAGE_HINT.ask_platform ? "/check" : ""));
  if (!r.ok || read !== PAGE_HINT_READ) return;
  showPageHint(r.data.needed);
}

function showPageHint(needed){
  const isNew = PAGE_HINT_SEEN !== null && needed && needed.number !== PAGE_HINT_SEEN;
  const same = JSON.stringify(needed) === JSON.stringify(PAGE_HINT);
  PAGE_HINT = needed; PAGE_HINT_SEEN = needed ? needed.number : 0;
  if (!same) renderPageHint();
  if (isNew) setDockClosed(false);   // the student pressed a button of the page a moment ago. The focus stays there
}

function renderPageHint(){
  const box = document.getElementById("page-hint");
  if (!PAGE_HINT) return box.replaceChildren();
  const {title, text, say, buttons, details} = PAGE_HINT;
  const more = el("div", {});
  more.innerHTML = detailsBox(details, false, "");   // it uses esc() for each text
  box.replaceChildren(el("div", {class: "card need", role: "alert"}, el("h2", {}, title), el("p", {}, text),
    ...(say ? [el("p", {class: "say-this"}, say)] : []), ...(details ? [more] : []),
    el("div", {class: "row"}, ...buttons.map((one, i) => hintButton(one, i)),
      el("button", {class: "save ghost small", type: "button", onclick: closePageHint}, "先不要"))));
}

// The first button is the main one.
function hintButton(one, i){
  const button = el("button", {class: `save small${i ? " ghost" : ""}`, type: "button", id: `hint-${i}`,
                               onclick: () => pressHint(one, button)}, one.text);
  return button;
}

function pressHint(one, button){
  if (one.do === "copy") return copyForAgent(button, PAGE_HINT.say);
  if (one.do === "settings") return openSettings();
  if (one.do === "choose") return chooseForPage();
  // page: at the end the window says to go back to the page. VCStage does not ask the question again.
  openAgentWindow(one.do, one.file, {name: one.name, agent_id: one.agent_id, want: one.want, page: one.is_last_step ? 1 : null});
}

// 選一個: who answers the pages that name no agent.
async function chooseForPage(){
  const r = await getJSON("/api/project-agents");
  if (r.ok && r.data.pages) chooseForUnnamed(r.data.agents, r.data.pages.unnamed || {pages: [], default: ""});
}

async function closePageHint(){
  const {number} = PAGE_HINT;
  const r = await postJSON("/api/project-agents/needed/close", {number});
  if (!r.ok) return;
  if (PAGE_HINT && PAGE_HINT.number === number) showPageHint(null);
  if (!SETTINGS_OPEN) document.getElementById("dmsg").focus();
  loadPageHint();
}

// In the chat it is above the messages, and in the settings above the steps. It never scrolls away.
function placePageHint(){
  const next = SETTINGS_OPEN ? document.getElementById("settings") : document.getElementById("messages");
  next.before(document.getElementById("page-hint"));
}
