// Step 2 of the 連線設定, the Space on top (docs/design/make-agent.md, sections 11.1 and 11.2): 選 Space, 換 Space and
// 重新建立名單. settings.js holds SET and draws the step. The backend decides if there is a question first.

// SET.move: the Space that the student wants, and what the student answered:
// {space_id, confirmed, without_old, question}. question: the code of the answer that asked.
const SPACE_QUESTIONS = {agents_move: {yes: "換過去", answer: {confirmed: true}},
                         old_agent_gone: {yes: "繼續", answer: {without_old: true}}};

const nameOfSpace = id => (SET.spaces.find(space => String(space.id) === String(id)) || {name: String(id)}).name;
const seesSpace = id => SET.spaces.some(space => String(space.id) === String(id));

function spaceChoice(){
  const chosen = SET.rebuild ? SET.rebuildSpace : SET.move ? SET.move.space_id : STATUS.space_id;
  const closed = !SET.rebuild && STATUS.space_id && !seesSpace(STATUS.space_id);
  const options = SET.spaces.map(space =>
    `<option value="${esc(space.id)}" ${String(space.id) === String(chosen) ? "selected" : ""}>${esc(space.name)}（${esc(space.id)}）</option>`);
  const select = `<div class="fld">Space<select id="f-space" onchange="pickSpace(this.value)" ${SET.spaceBusy ? "disabled" : ""}>
    <option value="">請選擇</option>${options.join("")}</select></div>`;
  const said = (SET.selMsg ? `<div class="msgline ${SET.selOk ? "okm" : "err"}" role="status">${esc(SET.selMsg)}</div>` : "")
    + detailsBox(SET.selDetails, SET.selOpen, "SET.selOpen = this.open");
  if (SET.rebuild) return `<div class="note">正在重新建立名單。請選 Space，再按「重新建立」。壞掉的 agents.json 會改名留著。</div>${select}
    <div class="row"><button class="save ghost" onclick="rereadList()" ${SET.spaceBusy ? "disabled" : ""}>取消</button>
      <button class="save" onclick="rebuildList()" ${SET.rebuildSpace && !SET.spaceBusy ? "" : "disabled"}>重新建立</button></div>${said}`;
  return select + (closed ? `<div class="note">你的帳號看不到這個專案的 Space（${esc(STATUS.space_id)}）。請選自己的 Space。</div>` : "")
    + spaceQuestion() + said;
}

function spaceQuestion(){
  const question = SET.move && SPACE_QUESTIONS[SET.move.question];
  if (!question) return "";
  const text = SET.move.question === "agents_move"
    ? `換到「${nameOfSpace(SET.move.space_id)}」以後，這個專案的 agent 要重新接上。` : "這個專案原來的 agent 不能用了。要不帶它繼續嗎？";
  return `<div class="note" role="alert"><p>${esc(text)}</p><div class="row">
    <button class="save ghost small" id="space-no" onclick="stopMove()" ${SET.spaceBusy ? "disabled" : ""}>取消</button>
    <button class="save small" onclick="answerMove()" ${SET.spaceBusy ? "disabled" : ""}>${question.yes}</button></div></div>`;
}

const saySpace = (text, ok = false, details = null) => Object.assign(SET, {selMsg: text, selOk: ok, selDetails: details, selOpen: false});

function pickSpace(id){
  saySpace("");
  if (SET.rebuild){ SET.rebuildSpace = id; return renderSettings(); }
  if (!id || id === STATUS.space_id) return stopMove();
  return moveTo({space_id: Number(id)});
}

function stopMove(){
  SET.move = null;
  renderSettings();
  document.getElementById("f-space")?.focus();
}

const answerMove = () => moveTo({...SET.move, ...SPACE_QUESTIONS[SET.move.question].answer});

async function moveTo(move){
  SET.move = {...move, question: null}; SET.spaceBusy = true;
  renderSettings();
  const r = await postJSON("/api/project-agents/space", move);
  SET.spaceBusy = false;
  if (!r.ok && SPACE_QUESTIONS[r.data.code]){
    SET.move = {...move, question: r.data.code};
    renderSettings();
    document.getElementById("space-no")?.focus();
    return;
  }
  SET.move = null;
  await spaceSaved(r, "");
}

async function rebuildList(){
  SET.spaceBusy = true; renderSettings();
  const r = await postJSON("/api/project-agents/rebuild", {space_id: Number(SET.rebuildSpace)});
  SET.spaceBusy = false;
  if (r.ok) SET.rebuild = false;
  await spaceSaved(r, "名單重新建立好了。" + (r.data.backup ? `壞掉的檔案留在 ${r.data.backup}。` : ""));
}

async function spaceSaved(r, text){
  if (r.status === 401) return handleAuthFail(r);
  if (r.ok){
    forgetAuth();   // step 3 is about the tools of this Space
    Object.assign(SET, {project: null, projectFiles: [], checked: false, limits: []});   // and so is the list
    TO_TOP = true;
  }
  saySpace(r.ok ? text : r.data.error || "沒有換。請再試一次。", r.ok, r.ok ? null : r.data.details);
  readGoneAgain();
  await syncAgent();   // the 聊天對象 has another App now, or it has none
  await refreshSettings();
  document.getElementById("f-space")?.focus();
}

// Show the empty choice. The broken agents.json stays as it is until 重新建立.
async function startRebuild(){
  saySpace("");
  Object.assign(SET, {rebuild: true, rebuildSpace: "", move: null});
  await refreshSettings();
}

async function rereadList(){
  saySpace("");
  SET.rebuild = false;
  readGoneAgain();
  await syncAgent();
  await refreshSettings();
}
