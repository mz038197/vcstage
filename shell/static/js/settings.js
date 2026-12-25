// Connection settings, shown inside the chat dock: 4 steps.
// Login, pick the agents of this project, authorize MCP 工具 and API tools, test.

const SET = {spaces: null, auth: null, loginMsg: "",
             move: null, spaceBusy: false,   // 換 Space (project-space.js)
             rebuild: false, rebuildSpace: "",   // 重新建立名單 was clicked, and the Space for the new one
             project: null, projectNote: "",   // the agents of this project (/api/project-agents); null = not read yet
             projectFiles: [],   // the rows of the project as the files alone say, before the platform answered
             pages: null,   // the lines under that list: the pages that name no agent
             projectDetails: null, projectOpen: false,   // the 詳細內容 of projectNote, and whether it is open
             limits: [],   // why some agents of the Space are maybe not in the list
             checked: false, noAnswer: false,   // the platform was asked for this list. It did not answer the last question
             reading: false,   // the list is on its way
             find: "",   // the words of the search
             talkAsks: null,   // {agent, error}: a question before the chat with this agent
             window: {url: null, problem: ""},   // the 確認視窗, or why there is none
             selMsg: "", selOk: false, selDetails: null, selOpen: false,   // the result under the Space
             revoke: null,   // {key: "mcp:3", busy}: the tool whose 撤銷 was clicked once; null = none
             revokeMsg: "", revokeOf: null,   // why a revoke failed, and {kind, id, state}: the tool, as it was then
             authBusy: false,   // authBusy: step 3 checks the tools now
             testState: "idle", testText: "", testErr: "", testDetails: null, testOpen: false,
             form: null};   // {base, email} typed in a failed login; STATUS stays what the server says

let AUTH_ASKED = 0;   // the number of the newest check in step 3

function isConfigured(){
  return isLoggedIn() && hasSpace() && STATUS.app_id;
}

// tool: something small at the right end of the title, e.g. 檢查中… in step 3
function stepCard(n, title, body, {locked = false, ok = false, tool = ""} = {}){
  return `<div class="card ${locked ? "locked" : ""} ${ok ? "ok" : ""}">
    <h2><span class="num">${n}</span>${title}${tool ? `<span class="cardtool">${tool}</span>` : ""}</h2>${body}</div>`;
}

function loginStep(){
  const s = STATUS;
  if (!sourceHas("login")) return sourceStep();   // agent-source.js
  if (s.logged_in) return stepCard(1, "登入 Agent Builder",
    `${sourceChoice()}<p>已登入：<b>${esc(s.email)}</b>（${esc(s.base_url)}）</p>
     <div class="row" style="margin-top:10px"><button class="save ghost" onclick="doLogout()">用別的帳號登入</button></div>`,
    {ok: true});
  const form = SET.form || {base: s.base_url, email: s.email};
  const restarted = s.email && !SET.loginMsg
    ? `<div class="note">程式重新啟動後，密碼不會保留。請再輸入一次密碼。</div>` : "";
  return stepCard(1, "登入 Agent Builder", `${sourceChoice()}${restarted}
    <div class="fld">Base URL（平台網址）<input id="f-base" value="${esc(form.base)}"
      placeholder="${s.mock ? "模擬模式可以隨便填" : "例：http://172.16.36.62"}"></div>
    <div class="fld">Email<input id="f-email" value="${esc(form.email)}" autocomplete="username"></div>
    <div class="fld">密碼（只放在這台電腦的記憶體，不會存檔）
      <input id="f-pass" type="password" autocomplete="current-password" onkeydown="if(event.key==='Enter')doLogin()"></div>
    <button class="save" id="b-login" onclick="doLogin()">登入</button>
    ${SET.loginMsg ? `<div class="msgline err">${esc(SET.loginMsg)}</div>` : ""}`);
}

// ---------- step 2. Its parts have their own files: project-space.js and agent-list.js, from top to bottom.
function selectStep(){
  if (!sourceHas("agent_list")) return peopleStep();   // agent-source.js
  const s = STATUS, title = "選擇 Space 和 agent";
  if (s.list_error && !SET.rebuild) return stepCard(2, title, `<p class="msgline err">${esc(s.list_error)}</p>
    <p class="msgline">修好 <code>agents.json</code> 以後，按「重新讀取」。也可以${s.logged_in ? "" : "先登入，再"}按「重新建立名單」。</p>
    <div class="row" style="margin-top:10px"><button class="save ghost" onclick="rereadList()">重新讀取</button>
      <button class="save ghost" onclick="startRebuild()" ${s.logged_in ? "" : "disabled"}>重新建立名單</button></div>`);
  const locked = !s.logged_in;
  let body;
  if (locked) body = `<p>先完成第 1 步。</p>`;
  else if (SET.spaces === null) body = `<p class="meta">讀取中&hellip;</p>`;
  else if (!SET.spaces.length) body = `<p class="msgline err">這個帳號看不到任何 Space，請問老師群組授權。</p>`;
  else body = spaceChoice();
  // The list of the agents has its own box, so it can change alone.
  const agents = `<div id="project-agents">${agentList()}</div>`;
  const problem = (SET.project || []).some(a => String(a.app_id) === s.app_id && !a.can_chat);   // of the 聊天對象
  return stepCard(2, title, body + agents, {locked, ok: !locked && s.space_id && s.app_id && !problem});
}

// A new render makes new buttons. The one with the focus gets it back, so the keyboard stays in its place. In a row of a
// list the button must be in the same row again. When it is gone, the name of the row gets the focus.
function keepFocus(box, render){
  const now = document.activeElement, key = box.contains(now) ? now.closest("[data-row]")?.dataset.row : undefined;
  const part = () => key === undefined ? box : [...box.querySelectorAll("[data-row]")].find(row => row.dataset.row === key);
  const all = () => [...(part()?.querySelectorAll("button, summary, select, .authgo, .box, .who, .light") || [])];
  const at = all().indexOf(now), text = at < 0 ? "" : now.textContent, id = at < 0 ? "" : now.id;
  render();
  if (at < 0) return;
  const named = all().find(one => id && one.id === id), same = all()[at];
  const next = named || (same && same.textContent === text && same.id === id ? same : key === undefined ? null : part()?.querySelector(".who"));
  next?.focus({preventScroll: !!box.closest("#settings")});   // there keepPlace() scrolls
}

// The state of one tool, from the server's check (docs/adr/0003), and what the student sees:
// a light (lights.js), the name, and one button or one short text.
// ok | none: not linked | expired: the link does not work | broken: the check failed, and nothing shows
// that the authorization is the cause. Most of the time the tool's server does not work
// | unknown: linked, but the check could not run
const AUTH_STATE = {
  ok:      {say: "能用", look: "good", revoke: true},
  none:    {say: "還沒連結", look: "gray"},
  expired: {say: "連結失效", look: "red"},
  broken:  {say: "無法使用", look: "red"},
  unknown: {say: "無法確認", look: "gray", revoke: true},
};
const authStateOf = l => l.state || (l.connected ? "unknown" : "none");

const isRevoking = (kind, l) => !!SET.revoke && SET.revoke.busy && SET.revoke.key === `${kind}:${l.id}`;

// 連結 opens the page of the platform. On a red row it revokes the old authorization first (linkAgain).
function linkButton(kind, l){
  const state = authStateOf(l);
  // While a check runs, this row can be old: the student can have a new authorization, and linkAgain would revoke it.
  const wait = SET.authBusy || (SET.revoke && SET.revoke.busy);
  const name = `aria-label="連結 ${esc(l.name)}"`;
  if (state === "none") return `<a class="authgo" ${name} href="${esc(l.url)}" target="_blank" rel="noopener">連結</a>`;
  if (state === "broken") return `<span class="cannot" aria-hidden="true">${AUTH_STATE.broken.say}</span>`;   // the light says it too
  if (state !== "expired" || isRevoking(kind, l)) return "";
  return `<button class="authgo" ${name} onclick="linkAgain('${kind}', ${Number(l.id)})" ${wait ? "disabled" : ""}>連結</button>`;
}

// 撤銷, for a tool with an authorization record (connected). The state is not enough:
// a tool that needs no authorization can check as ok with no record, and there is nothing to revoke.
// The first click turns the button into 確定撤銷？; the second click revokes.
function revokeButton(kind, l){
  if (isRevoking(kind, l)) return `<button class="authrevoke" disabled>撤銷中…</button>`;   // also after 連結 on a red row
  if (!l.connected || !AUTH_STATE[authStateOf(l)].revoke) return "";
  const key = `${kind}:${l.id}`, r = SET.revoke && SET.revoke.key === key ? SET.revoke : null;
  const busy = SET.revoke && SET.revoke.busy;   // one revoke at a time
  if (!r) return `<button class="authrevoke" aria-label="撤銷 ${esc(l.name)}" onclick="askRevoke('${key}')" ${busy ? "disabled" : ""}>撤銷</button>`;
  return `<button class="authrevoke sure" onclick="doRevoke('${kind}', ${Number(l.id)})">確定撤銷？</button>
       <button class="authrevoke" onclick="askRevoke(null)">取消</button>`;
}

// One group of authorization links: the MCP 工具 (kind "mcp") or the API tools (kind "api").
function authGroup(title, kind, items){
  if (!items.length) return "";
  return `<div class="authgrp"><div class="authh">${title}</div><ul class="authlist">${items.map(l => {
    const st = AUTH_STATE[authStateOf(l)];
    return `<li>${light(`${kind}-${Number(l.id)}`, st.look, st.say)}<span class="authname">${esc(l.name)}</span>${linkButton(kind, l)}${revokeButton(kind, l)}</li>`;
  }).join("")}</ul></div>`;
}

function authStep(){
  if (!sourceHas("tool_links")) return noLinksStep();   // agent-source.js
  const s = STATUS, locked = !(s.logged_in && s.space_id);   // it needs no agent
  const a = SET.auth;
  let body, ok = false;
  if (locked) body = `<p>先完成第 1、2 步。</p>`;
  else if (!a) body = `<p class="meta">檢查授權中&hellip;</p>`;
  else if (a.error) body = `<p class="msgline err">${esc(a.error)}</p>
    <p class="msgline meta">關掉連線設定再打開，就會再檢查一次。</p>`;
  else {
    const all = [...a.mcp, ...a.api];
    ok = all.length > 0 && all.every(l => authStateOf(l) === "ok");
    body = !all.length
      ? `<p>這個 Space 沒有要你授權的 MCP 工具或 API 工具。</p>
         <p class="meta">你的 agent 要用 MCP 改這個專案。如果老師說要授權，但這裡是空的，請問老師。</p>`
      : `${authGroup("MCP 工具", "mcp", a.mcp)}${authGroup("API 工具", "api", a.api)}`;
    if (SET.revokeMsg) body += `<div class="msgline err">${esc(SET.revokeMsg)}</div>`;
  }
  const tool = !locked && a && SET.authBusy ? `<span class="meta">檢查中…</span>` : "";
  return stepCard(3, "授權 MCP 和 API 工具", body, {locked, ok, tool});
}

function testStep(){
  const s = STATUS, locked = !isConfigured();
  const running = SET.testState === "running";
  const out = SET.testState === "idle" ? "" :
    `<div class="testout">${esc(SET.testText)}${running ? '<span class="caret"></span>' : ""}</div>
     ${SET.testErr ? `<div class="msgline err">${esc(SET.testErr)}</div>` : ""}
     ${detailsBox(SET.testDetails, SET.testOpen, "SET.testOpen = this.open")}`;
  return stepCard(4, "測試",
    `<p>送出「請用一句話介紹你自己」，看看${s.agent ? `「${esc(s.agent)}」` : " agent "}有沒有回答。</p>
     <button class="save" onclick="doTest()" ${running || locked ? "disabled" : ""}>${running ? "等待回覆中…" : "送出測試訊息"}</button>${out}`,
    {locked, ok: SET.testState === "ok"});
}

function doneCard(){
  if (SET.testState !== "ok") return "";
  return `<div class="card done"><h2>設定完成</h2>
    <p>現在可以和你的 agent 對話。agent 改了 <code>stage/</code> 裡的檔案，中間的舞台會自動更新。</p>
    <div class="row" style="margin-top:10px"><button class="save" onclick="closeSettings()">開始對話</button></div></div>`;
}

function renderSettings(){
  const el = document.getElementById("settings");
  hideTip();   // its light goes away
  if (!STATUS){
    el.innerHTML = `<div class="card"><p>連不到本機程式。請確認終端機裡的程式還在執行，再按 F5 重新整理。</p></div>`;
    return;
  }
  if (!document.getElementById("set-1"))
    el.innerHTML = [1, 2, 3, 4, 5].map(n => `<div id="set-${n}"></div>`).join("");
  keepPlace(() => [loginStep, selectStep, authStep, testStep, doneCard].forEach((step, n) => {
    const box = document.getElementById("set-" + (n + 1)), now = document.activeElement;
    // Steps 3 and 4 can finish while the student types in the search field of step 2. Do not take that field away.
    if (n === 1 && STATUS.logged_in && now && now.type === "text" && box.contains(now)) return;
    keepFocus(box, () => { box.innerHTML = step(); });
  }));
  goToList();
  breatheTogether();
}

// Load whatever the current step needs, then render.
// opened: the student opened the screen now, so old answers about the Space do not count.
async function refreshSettings(opened){
  await loadStatus();
  renderSettings();
  if (!sourceHas("tool_links")) loadRouterLink();   // router-link.js. Do not wait for the router
  if (STATUS && !sourceHas("agent_list")){ await loadPartner(); return renderSettings(); }
  if (STATUS) loadProjectAgents(opened ? "?opened=1" : "");   // it asks the platform too: do not wait for it
  if (!STATUS || !STATUS.logged_in || (STATUS.list_error && !SET.rebuild)) return;
  if (SET.spaces === null){
    const r = await getJSON("/api/spaces");
    if (!r.ok) return handleAuthFail(r);
    SET.spaces = r.data.spaces;
  }
  renderSettings();
  if (STATUS.space_id && (opened || !SET.auth)){
    SET.revokeMsg = "";
    await loadAuth();
  }
}

function handleAuthFail(r){
  if (r.status === 401){ SET.loginMsg = r.data.error || "登入已失效，請重新登入。"; resetLoginData(); }
  refreshSettings();
}
function resetLoginData(){
  forgetAuth();
  Object.assign(SET, {spaces: null, move: null, spaceBusy: false, rebuild: false,
                      selMsg: "", selDetails: null,
                      project: null, projectNote: "", projectFiles: [], pages: null,
                      checked: false, find: "", talkAsks: null, limits: [], reading: false, noAnswer: false});
  startList();
}

// The one login call, for the settings step and the dock's re-login card.
// Returns the API answer; on success it resets the cached lists and STATUS.
async function submitLogin(base, email, password){
  const r = await postJSON("/api/login", {base_url: base, email, password});
  if (r.ok){
    SET.loginMsg = ""; SET.form = null; resetLoginData();
    await loadStatus();
    onLoginChanged();
  }
  return r;
}

async function doLogin(){
  const base = document.getElementById("f-base").value.trim();
  const email = document.getElementById("f-email").value.trim();
  const pass = document.getElementById("f-pass");
  const btn = document.getElementById("b-login");
  btn.disabled = true; btn.textContent = "登入中…";
  const r = await submitLogin(base || (STATUS.mock ? "http://mock.local" : ""), email, pass.value);
  pass.value = "";
  if (!r.ok){
    SET.loginMsg = r.data.error || "登入失敗。";
    SET.form = {base, email};
    renderSettings(); return;
  }
  await refreshSettings();
}

async function doLogout(){
  await postJSON("/api/logout");   // the server also forgets the Email
  resetLoginData(); SET.testState = "idle";
  await refreshSettings();
  onLoginChanged();
}

// The MCP 工具 and API tools of this Space, and whether each authorization still works.
// The server checks each one on the platform, so this takes a few seconds. The old list stays until the answer is here.
async function loadAuth(){
  if (SET.revoke && SET.revoke.busy) return;   // the end of the revoke checks
  const mine = ++AUTH_ASKED;
  SET.revoke = null; SET.authBusy = true;
  renderSettings();
  const r = await getJSON("/api/oauth_links");
  if (mine !== AUTH_ASKED) return;   // a newer check or a revoke started: this answer can be from before it
  SET.authBusy = false;
  if (r.status === 401) return handleAuthFail(r);
  SET.auth = r.ok ? r.data : {error: r.data.error || "讀不到要授權的工具。"};
  const of = SET.revokeOf, l = of && authTool(of.kind, of.id);
  // The student solved it somewhere else: the authorization is gone, or the one that did not work now works.
  const state = l && authStateOf(l);
  if (l && state !== "expired" && (!l.connected || (of.state === "expired" && state === "ok"))) SET.revokeMsg = "";
  renderSettings();
}

const authTool = (kind, id) => SET.auth?.[kind]?.find(one => one.id === id);

// Another Space or another login: the list, and a check that runs now, are about the old one.
function forgetAuth(){
  AUTH_ASKED++;
  Object.assign(SET, {auth: null, authBusy: false, revoke: null, revokeMsg: ""});
}

// The student links a tool in another tab or window. When they come back to VCStage, step 3 checks again.
function wireAuth(){
  let away = false;
  const leave = () => { away = true; };
  const comeBack = () => {
    if (!away) return;
    away = false;
    if (SETTINGS_OPEN && STATUS && STATUS.logged_in && STATUS.space_id) loadAuth();
  };
  // A click in the stage takes the focus from this page too, but the student is still here.
  window.addEventListener("blur", () => { if (document.activeElement?.tagName !== "IFRAME") leave(); });
  window.addEventListener("focus", comeBack);
  document.addEventListener("visibilitychange", () => document.hidden ? leave() : comeBack());
}

// The first click on 撤銷 only asks. key null = 取消.
function askRevoke(key){
  if (SET.revoke && SET.revoke.busy) return;
  SET.revoke = key ? {key, busy: false} : null; SET.revokeMsg = "";
  renderSettings();
}

// Revoke one authorization on the platform, then check every tool again. onAnswer(ok) runs before that check.
async function doRevoke(kind, id, onAnswer = () => {}){
  AUTH_ASKED++; SET.authBusy = false;   // a check that runs now is too old
  const mine = SET.revoke = {key: `${kind}:${id}`, busy: true}, l = authTool(kind, id);
  SET.revokeMsg = ""; renderSettings();
  const r = await postJSON("/api/oauth_revoke", {kind, id});
  onAnswer(r.ok);
  if (SET.revoke !== mine) return;   // forgetAuth: another Space or login now
  SET.revoke = null;
  if (r.status === 401) return handleAuthFail(r);
  if (r.ok){
    // Not linked from now on. An old red row on the screen could revoke the new authorization.
    if (l) Object.assign(l, {connected: false, state: "none"});
    return loadAuth();
  }
  SET.revokeMsg = r.data.error || "撤銷失敗，請再試一次。";
  SET.revokeOf = l && {kind, id, state: authStateOf(l)};
  return loadAuth();
}

// 連結 on a red row: revoke the old authorization, then open the page of the platform. The tab opens in the click itself,
// because a browser can block a tab that opens later. When it blocks this one too, the row is gray after the check, and 連結 opens the page.
function linkAgain(kind, id){
  if (SET.revoke && SET.revoke.busy) return;
  const l = authTool(kind, id), tab = window.open("", "_blank");
  if (tab){ tab.opener = null; tab.document.body.textContent = "正在打開連結頁…"; }
  return doRevoke(kind, id, ok => { if (tab) ok ? tab.location.replace(l.url) : tab.close(); });
}

async function doTest(){
  SET.testState = "running"; SET.testText = ""; SET.testErr = ""; SET.testDetails = null; SET.testOpen = false;
  renderSettings();
  let failed = false;
  const app = chatAppId();   // the agent that this step names. Another tab can change it
  await streamChat({message: "請用一句話介紹你自己", test: true, app_id: app}, ev => {
    if (ev.delta){ SET.testText += ev.delta; renderSettings(); }
    if (ev.error){ failed = true; SET.testErr = ev.error; SET.testDetails = ev.details; if (ev.code === "auth") resetLoginData(); }
  });
  SET.testState = failed || !SET.testText ? "err" : "ok";
  if (!failed && !SET.testText) SET.testErr = "agent 沒有回覆文字。請檢查 agent 的設定。";
  await refreshSettings();
  checkStage();
}
