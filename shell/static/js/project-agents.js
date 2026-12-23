// Step 2 of the 連線設定, the first list: the agents of this project (docs/design/make-agent.md, sections 3 and 15.1).
// The buttons open the 確認視窗 (agent-window.js). settings.js holds SET and draws the step.

function projectAgents(){
  const ready = !!STATUS.logged_in && !STATUS.list_error;   // without a login the list is only to look at
  const placed = placedRows("made"), sub = placed.findIndex(one => one.key === PLACES.made?.firstUnused);
  const rows = placed.map((one, i) => one.at === null ? leftRow(one, whyNotInProject(one.row))
    : projectRow(one.row, one.at, ready, {isFirst: i === sub, isUnder: sub >= 0 && i >= sub})).join("");
  const list = (rows ? `<div class="box" id="box-made"><ul class="made">${rows}</ul></div>` : "")
    + (SET.project === null ? `<p class="meta">讀取中&hellip;</p>`
      : SET.project.length ? "" : `<p class="nobody">還沒有 agent。按「＋ 建立 agent」，或告訴 Coding Agent 你想做什麼。${
        SET.space && SET.space.agents.length ? "也可以從下面選一個來聊。" : ""}</p>`);
  return `<div class="sethead"><h3>Agent 設定</h3>
      <button class="save small" id="make-agent" onclick="makeAgent()" ${ready && SET.window.url ? "" : "disabled"}>＋ 建立 agent</button></div>
    ${SET.window.problem ? `<div class="note">${esc(SET.window.problem)}</div>` : ""}
    <p class="talk-why" ${SENDING ? "" : "hidden"}>${esc(waitToSwitch())}</p>
    ${SET.projectNote ? `<div class="note">${esc(SET.projectNote)}${projectDetails("", SET.projectDetails)}</div>` : ""}
    ${foldHead("made", projectFacts())}${foldBody("made", list + otherPages(ready))}`;
}

// The numbers in the title. counted_as: agents_order.py.
function projectFacts(){
  if (SET.project === null) return `<span class="no">讀取中&hellip;</span>`;
  const badge = (kind, text, look) => {
    const n = SET.project.filter(a => a.counted_as.includes(kind)).length;
    return n ? ` <span class="badge ${look}">${n} 個${text}</span>` : "";
  };
  const needed = SET.project.find(a => a.needed);
  return countOf(SET.project.length) + badge("problem", "有問題", "bad") + badge("changed", "有修改，還沒送出", "")
    + badge("not_sent", "還沒送出", "") + badge("unused", "還沒有網頁用到", "quiet")
    + (SET.project.length && (!STATUS.logged_in || SET.noAnswer) ? ` <span class="no">還沒檢查平台</span>` : "")
    + (needed ? ` <span class="badge need">網頁需要「${esc(needed.name)}」</span>` : "");
}

// The row of 「這個專案在用」 in each new list: the name of the file stays when the agent gets another name.
function projectKey(a){ return a.file !== null ? `file:${a.file}` : `name:${a.name}`; }

// An agent that is not in this list any more. Its row stays until the next order, so the others do not move.
const leftRow = ({key, row}, why) => `<li data-row="${esc(key)}"><span class="who" tabindex="-1">${esc(row.name)}</span><p class="small">${why}</p></li>`;
const whyNotInProject = a => SET.space && SET.space.agents.some(other => other.linked === a.name) ? "沒有網頁用它了，所以它在「Space 裡其他的」。"
  : a.state === "not_connected" ? "沒有網頁寫這個名字了。" : "已經拿掉了。";

const projectDetails = (key, details) =>
  detailsBox(details, SET.projectOpen[key], `SET.projectOpen[${JSON.stringify(key)}] = this.open`);

// A button of a.buttons. A connected agent has no file, so its name says which one it is.
function openRowWindow(i, n){
  const a = SET.project[i], one = a.buttons[n];
  openAgentWindow(one.do, a.file, a.file === null ? {name: a.name, want: one.want} : {});
}

// Two agents with the same name show their numbers, in the lists and in the menu of the chat (docs/design/make-agent.md,
// sections 3.3 and 7.8). It gives HTML.
function numberOf(a){
  const all = [...(SET.project || []), ...(SET.space ? SET.space.agents : []), ...PARTNER.agents, ...(PARTNER.partner ? [PARTNER.partner] : [])];
  const isTwo = isNumber(a.agent_id) && all.some(other => other.name === a.name && isNumber(other.agent_id) && other.agent_id !== a.agent_id);
  return isTwo ? ` <span class="no">編號 ${esc(a.agent_id)}</span>` : "";
}
const isNumber = value => typeof value === "number";   // an old 名單 has no number of the agent

// The name of a row opens the window of the agent (agent-window/agent.js). Its id brings the focus back after the window
// closes, so it stays the same in each new list.
const agentName = (a, key, open) => `<button type="button" class="who" id="who-${esc(key)}" onclick="${open}">${esc(a.name)}</button>`;
function openAgent(i){
  const a = SET.project[i];
  openAgentWindow("agent", a.file, a.file === null ? {name: a.name} : {});
}

// a.buttons: what the backend allows for this state. Its text and its "do" are for openAgentWindow().
// place: {isFirst, isUnder}, for the small title 還沒有網頁用到.
function projectRow(a, i, ready, place){
  const isMain = (one, n) => a.file === null ? n === 0 : one.do === "send";
  const change = main => a.buttons.map((one, n) => isMain(one, n) !== main ? "" :
    `<button class="save ${main ? "" : "ghost "}small${one.do === "delete" ? " del" : ""}" id="agent-${esc(one.do)}-${esc(a.file ?? `${one.want}-${a.name}`)}"
      onclick="openRowWindow(${i}, ${n})" ${SET.window.url ? "" : "disabled"}>${esc(one.text)}</button>`).join("");
  const talk = a.can_chat ? `<button class="save ghost small talk" onclick="talkTo(SET.project[${i}])" ${busy() ? "disabled" : ""}>和它聊</button>` : "";
  const login = !STATUS.logged_in && (a.buttons.length || a.can_chat)
    ? `<button class="save ghost small nologin" onclick="goToLogin()">先登入</button>` : "";
  const buttons = (ready ? change(true) + talk + change(false) : login)
    + (a.to_copy ? `<button class="save ghost small nologin" onclick="copyForAgent(this, SET.project[${i}].to_copy)">複製給 Coding Agent</button>` : "");
  return `<li data-row="${esc(projectKey(a))}" ${a.needed ? `class="needed"` : ""}>${place.isFirst ? `<p class="sub">還沒有網頁用到</p>` : ""}${agentName(a, projectKey(a), `openAgent(${i})`)}${
      numberOf(a)}${
      a.other_project ? ` <span class="no">（別的專案做的）</span>` : ""}${a.label ? ` <span class="badge ${a.counted_as.includes("problem") ? "bad" : ""}">${esc(a.label)}</span>` : ""}${
      a.needed ? ` <span class="badge need">網頁需要它</span>` : ""}
    ${a.purpose ? `<p class="does">${esc(a.purpose)}</p>` : ""}
    ${[a.text, ...a.notes].filter(Boolean).map(text => `<p class="small">${esc(text)}</p>`).join("")}
    ${a.used || place.isUnder ? "" : `<p class="small">還沒有網頁用到</p>`}${pagesOfAgent(a)}
    ${a.rename ? `<div class="note">${esc(a.rename.text)}<div class="row"><button class="save ghost small nologin" id="rename-${esc(a.file || a.name)}"
      onclick="copyForAgent(this, SET.project[${i}].rename.say)">複製給 Coding Agent 的話</button></div></div>` : ""}
    ${projectDetails(a.file || a.name, a.details)}
    ${buttons ? `<div class="row">${buttons}</div>` : ""}</li>`;
}

// 先登入: go to step 1. Nothing starts by itself after the login.
function goToLogin(){
  const field = document.getElementById(document.getElementById("f-email")?.value ? "f-pass" : "f-email");
  field?.scrollIntoView({block: "center"});
  field?.focus({preventScroll: true});
}

async function copyForAgent(button, text){
  const label = button.dataset.label ??= button.textContent;   // a second click comes while the button says 已複製
  const copied = await copyText(text);
  clearTimeout(button.backAgain);
  button.textContent = copied ? "已複製" : "複製不了，請自己選取文字";
  button.backAgain = setTimeout(() => { button.textContent = label; }, 2000);
}

function renderProjectAgents(){
  const box = document.getElementById("project-agents");
  if (box && STATUS) keepPlace(() => keepFocus(box, () => { box.innerHTML = projectAgents(); }));
}

// During a reply nobody can change the agent of the chat. dock.js calls this when that changes.
function syncTalkButtons(){
  document.querySelectorAll("#project-agents .talk, #space-agents .talk").forEach(button => { button.disabled = busy(); });
  document.querySelectorAll("#project-agents .talk-why").forEach(text => {
    text.hidden = !SENDING; text.textContent = waitToSwitch();
  });
}

// Read the list again: first from the files, then with what the platform says. Call it after each change of an agent.
let PROJECT_READ = 0;   // only the newest read may show its answer
let PROJECT_CHECK = null;   // the last question to the platform
// query: "" uses the answers that VCStage has. "?opened=1" and "?again=1": server.py, check_project_agents.
async function loadProjectAgents(query = ""){
  const read = ++PROJECT_READ, isOld = () => read !== PROJECT_READ;
  if (query === "?again=1") ORDER_WAITS = "always";
  const show = isLast => {
    if (isLast) SET.reading = false;
    orderAfterAnswer(isLast);
    renderProjectAgents(); renderSpaceAgents();
  };
  const files = await getJSON("/api/project-agents");
  if (isOld()) return;
  if (files.ok){
    // What the platform said about a row stays until the new answer, so the row does not change two times.
    SET.project = files.data.agents.map(withPlatformAnswer);
    SET.projectFiles = files.data.agents; SET.window = files.data.window; SET.pages = files.data.pages;
    if (files.data.space) SET.space = files.data.space;
    followNeed(files.data.needed); followNewRow();
  }
  SET.projectNote = files.ok ? "" : files.data.error || "讀不到清單。";
  SET.projectDetails = files.data.details || null;
  const asksPlatform = files.ok && !files.data.error && !!STATUS && STATUS.logged_in;
  show(!asksPlatform);
  if (!asksPlatform) return;
  PROJECT_CHECK = getJSON("/api/project-agents/check" + query);
  const checked = await PROJECT_CHECK;
  if (isOld()) return;
  if (checked.status === 401){ SET.reading = false; return handleAuthFail(checked); }
  if (checked.ok){ SET.project = checked.data.agents; SET.window = checked.data.window; SET.pages = checked.data.pages; }
  else SET.project = SET.projectFiles;
  SET.noAnswer = !checked.ok || checked.data.no_answer;
  SET.projectNote = checked.ok ? checked.data.note || "" : "現在連不到平台，所以先照專案裡的檔案顯示。";
  SET.projectDetails = checked.data.details || null;
  SET.space = checked.ok ? checked.data.space : {agents: SET.space ? SET.space.agents : [], notes: ["現在讀不到。"], failed: true,
                                                 details: checked.data.details || null};
  if (checked.ok) followNeed(checked.data.needed);
  sayNewStates();
  show(true);
  renderWhoBar(); loadPartnerTools();
  if (PARTNER_GONE && !SENDING) syncChatLog();   // it lists who can take over
}

// agents-change of the stage events: a file of the agents changed, or a page asks another agent now.
// It reads only the files. What the platform said about a row stays, as long as the files say the same about it.
let FILES_CHANGE = 0;
async function projectFilesChanged(){
  if (LOCAL_URL || !STATUS) return;
  readGoneAgain();
  await syncAgent();   // the 聊天對象 can be another one
  if (!SETTINGS_OPEN || !STATUS) return;   // openSettings() reads the list again
  await PROJECT_CHECK;
  const read = PROJECT_READ, change = ++FILES_CHANGE;
  const files = await getJSON("/api/project-agents");
  if (read !== PROJECT_READ || change !== FILES_CHANGE || !files.ok) return;   // a newer read has the new files
  const rows = files.data.agents;
  SET.project = rows.map(withPlatformAnswer);
  SET.projectFiles = rows; SET.pages = files.data.pages; SET.window = files.data.window;
  if (files.data.space) SET.space = {...files.data.space, agents: files.data.space.agents.map(withSpaceNotes)};
  followNeed(files.data.needed); sayNewStates();
  renderSettings();
  renderProjectAgents(); renderSpaceAgents();   // also while the student types in the search field
}

const PAGE_FIELDS = ["used", "pages", "unnamed_pages", "maybe_pages", "unloaded_files", "rename", "needed", "counted_as", "order"];
const isSameAgent = (one, other) => one.file || other.file ? one.file === other.file : one.name === other.name && one.app_id === other.app_id;
const withoutPages = row => JSON.stringify(Object.entries(row).filter(([field]) => !PAGE_FIELDS.includes(field)));

function withPlatformAnswer(row){
  const before = SET.projectFiles.find(a => isSameAgent(a, row)), shown = (SET.project || []).find(a => isSameAgent(a, row));
  if (!before || !shown || withoutPages(before) !== withoutPages(row)) return row;
  const now = {...shown, ...Object.fromEntries(PAGE_FIELDS.map(field => [field, row[field]]))};
  if (shown.state !== before.state){   // the files do not know this state, so they do not know its place
    now.order = shown.order;
    now.counted_as = [...shown.counted_as.filter(kind => kind !== "unused"), ...row.counted_as.filter(kind => kind === "unused")];
  }
  return now;
}
