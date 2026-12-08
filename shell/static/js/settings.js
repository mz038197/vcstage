// Agent settings, shown inside the chat dock: 4 steps.
// Login, pick Space/App, authorize MCP Servers and API tools, test.

const SET = {spaces: null, apps: null, appsFor: null, auth: null, loginMsg: "", selMsg: "",
             revoke: null,   // {key: "mcp:3", busy}: the tool whose 撤銷授權 was clicked once; null = none
             revokeMsg: "",
             testState: "idle", testText: "", testErr: "",
             form: null};   // {base, email} typed in a failed login; STATUS stays what the server says

function isConfigured(){
  return STATUS && STATUS.logged_in && STATUS.space_id && STATUS.app_id;
}

// tool: a small button at the right end of the title, e.g. 重新檢查 in step 3
function stepCard(n, title, body, {locked = false, ok = false, tool = ""} = {}){
  return `<div class="card ${locked ? "locked" : ""} ${ok ? "ok" : ""}">
    <h2><span class="num">${n}</span>${title}${tool ? `<span class="cardtool">${tool}</span>` : ""}</h2>${body}</div>`;
}

function loginStep(){
  const s = STATUS;
  if (s.logged_in) return stepCard(1, "登入 Agent Builder",
    `<p>已登入：<b>${esc(s.email)}</b>（${esc(s.base_url)}）</p>
     <div class="row" style="margin-top:10px"><button class="save ghost" onclick="doLogout()">用別的帳號登入</button></div>`,
    {ok: true});
  const form = SET.form || {base: s.base_url, email: s.email};
  const restarted = s.email && !SET.loginMsg
    ? `<div class="note">程式重新啟動後，密碼不會保留。請再輸入一次密碼。</div>` : "";
  return stepCard(1, "登入 Agent Builder", `${restarted}
    <div class="fld">Base URL（平台網址）<input id="f-base" value="${esc(form.base)}"
      placeholder="${s.mock ? "模擬模式可以隨便填" : "例：http://172.16.36.62"}"></div>
    <div class="fld">Email<input id="f-email" value="${esc(form.email)}" autocomplete="username"></div>
    <div class="fld">密碼（只放在這台電腦的記憶體，不會存檔）
      <input id="f-pass" type="password" autocomplete="current-password" onkeydown="if(event.key==='Enter')doLogin()"></div>
    <button class="save" id="b-login" onclick="doLogin()">登入</button>
    ${SET.loginMsg ? `<div class="msgline err">${esc(SET.loginMsg)}</div>` : ""}`);
}

function selectStep(){
  const s = STATUS, locked = !s.logged_in;
  const opts = (items, cur) => (items || []).map(i =>
    `<option value="${esc(i.id)}" ${String(i.id) === String(cur) ? "selected" : ""}>${esc(i.name)}（${esc(i.id)}）</option>`).join("");
  let body;
  if (locked) body = `<p>先完成第 1 步。</p>`;
  else if (SET.spaces === null) body = `<p class="meta">讀取中&hellip;</p>`;
  else if (!SET.spaces.length) body = `<p class="msgline err">這個帳號看不到任何 Space，請問老師群組授權。</p>`;
  else body = `
    <div class="fld">Space<select id="f-space" onchange="loadApps(this.value)">
      <option value="">請選擇</option>${opts(SET.spaces, SET.appsFor ?? s.space_id)}</select></div>
    <div class="fld">App（你的 agent）<select id="f-app">
      <option value="">${SET.apps === null ? "先選 Space" : "請選擇"}</option>${opts(SET.apps, s.app_id)}</select></div>
    <button class="save" onclick="doSelect()">儲存</button>
    ${SET.selMsg ? `<div class="msgline ${SET.selMsg.startsWith("已") ? "okm" : "err"}">${esc(SET.selMsg)}</div>` : ""}`;
  return stepCard(2, "選擇 Space 和 App", body, {locked, ok: !locked && s.space_id && s.app_id});
}

// The state of one tool, from the server's check (docs/adr/0003):
// ok 正常 | none 未授權 | expired 授權失效 | broken 工具故障 | unknown 已授權過 (the check could not run)
const AUTH_STATE = {
  ok:      {label: "正常"},
  none:    {label: "未授權", link: "授權"},
  expired: {label: "授權失效", link: "重新授權", say: "平台還記得你授權過，但這個授權已經不能用了。請重新授權。"},
  broken:  {label: "工具故障", say: "這個工具的伺服器出錯了，或連不到。請告訴老師。"},
  unknown: {label: "已授權過", link: "重新授權", say: "無法確認授權還能不能用。如果 agent 用不了這個工具，請重新授權。"},
};
const authStateOf = l => l.state || (l.connected ? "unknown" : "none");

// 撤銷授權, for every tool with an authorization record (connected). The state is not enough:
// a tool that needs no authorization can check as 正常 with no record, and there is nothing to revoke.
// The first click turns the button into 確定撤銷？; the second click revokes.
function revokeButton(kind, l){
  if (!l.connected) return "";
  const key = `${kind}:${l.id}`, r = SET.revoke && SET.revoke.key === key ? SET.revoke : null;
  const busy = SET.revoke && SET.revoke.busy;   // one revoke at a time
  if (!r) return `<button class="authrevoke" onclick="askRevoke('${key}')" ${busy ? "disabled" : ""}>撤銷授權</button>`;
  return r.busy ? `<button class="authrevoke sure" disabled>撤銷中…</button>`
    : `<button class="authrevoke sure" onclick="doRevoke('${kind}', ${Number(l.id)})">確定撤銷？</button>
       <button class="authrevoke" onclick="askRevoke(null)">取消</button>`;
}

// One group of authorization links: the MCP 工具 (kind "mcp") or the API tools (kind "api").
function authGroup(title, kind, items){
  if (!items.length) return "";
  return `<div class="authgrp"><div class="authh">${title}</div><ul class="authlist">${items.map(l => {
    const key = authStateOf(l), st = AUTH_STATE[key];
    const badge = !st.label ? "" : key === "ok" ? `<span class="authok">${st.label}</span>`
                : `<span class="authbadge ${key}">${st.label}</span>`;
    const link = st.link ? `<a class="authgo" href="${esc(l.url)}" target="_blank" rel="noopener">${st.link}</a>` : "";
    return `<li><span class="authname">${esc(l.name)}</span>${badge}${link}${revokeButton(kind, l)}
      ${st.say ? `<span class="authsay">${st.say}</span>` : ""}</li>`;
  }).join("")}</ul></div>`;
}

function authStep(){
  const s = STATUS, locked = !(s.logged_in && s.space_id && s.app_id);
  const a = SET.auth;
  let body, ok = false;
  if (locked) body = `<p>先完成第 1、2 步。</p>`;
  else if (!a) body = `<p class="meta">檢查授權中&hellip;</p>`;
  else if (a.error) body = `<p class="msgline err">${esc(a.error)}</p>`;
  else {
    const all = [...a.mcp, ...a.api];
    ok = all.length > 0 && all.every(l => authStateOf(l) === "ok");
    body = !all.length
      ? `<p>這個 Space 沒有要你授權的 MCP 工具或 API 工具。</p>
         <p class="meta">你的 agent 要用 MCP 改這個專案。如果老師說要授權，但這裡是空的，請問老師。</p>`
      : `${authGroup("MCP 工具", "mcp", a.mcp)}${authGroup("API 工具", "api", a.api)}`;
    if (SET.revokeMsg) body += `<div class="msgline err">${esc(SET.revokeMsg)}</div>`;
  }
  const tool = locked ? "" : a ? `<button class="save ghost small" onclick="loadAuth(this)">重新檢查</button>`
                               : `<button class="save ghost small" disabled>檢查中…</button>`;
  return stepCard(3, "授權 MCP 和 API 工具", body, {locked, ok, tool});
}

function testStep(){
  const s = STATUS, locked = !(s.logged_in && s.space_id && s.app_id);
  const running = SET.testState === "running";
  const out = SET.testState === "idle" ? "" :
    `<div class="testout">${esc(SET.testText)}${running ? '<span class="caret"></span>' : ""}</div>
     ${SET.testErr ? `<div class="msgline err">${esc(SET.testErr)}</div>` : ""}`;
  return stepCard(4, "測試",
    `<p>送出「請用一句話介紹你自己」，看看 agent 有沒有回答。</p>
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
  if (!STATUS){
    el.innerHTML = `<div class="card"><p>連不到本機程式。請確認終端機裡的程式還在執行，再按 F5 重新整理。</p></div>`;
    return;
  }
  el.innerHTML =
    loginStep() + selectStep() + authStep() + testStep() + doneCard();
}

// Load whatever the current step needs, then render.
async function refreshSettings(){
  await loadStatus();
  renderSettings();
  if (!STATUS || !STATUS.logged_in) return;
  if (SET.spaces === null){
    const r = await getJSON("/api/spaces");
    if (!r.ok) return handleAuthFail(r);
    SET.spaces = r.data.spaces;
    if (STATUS.space_id) await loadApps(STATUS.space_id, true);
    renderSettings();
  }
  if (STATUS.space_id && STATUS.app_id && !SET.auth) await loadAuth();
}

function handleAuthFail(r){
  if (r.status === 401){ SET.loginMsg = r.data.error || "登入已失效，請重新登入。"; resetLoginData(); }
  refreshSettings();
}
function resetLoginData(){ SET.spaces = null; SET.apps = null; SET.appsFor = null; SET.auth = null; }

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

async function loadApps(spaceId, quiet){
  SET.apps = null; SET.appsFor = spaceId;
  if (!spaceId){ renderSettings(); return; }
  if (!quiet) renderSettings();
  const r = await getJSON("/api/apps?space_id=" + encodeURIComponent(spaceId));
  if (!r.ok){ SET.selMsg = r.data.error || "讀不到 App。"; if (r.status === 401) return handleAuthFail(r); }
  else SET.apps = r.data.apps;
  if (!quiet) renderSettings();
}

async function doSelect(){
  const space = document.getElementById("f-space").value, app = document.getElementById("f-app").value;
  if (!space || !app){ SET.selMsg = "請選 Space 和 App。"; renderSettings(); return; }
  const r = await postJSON("/api/select", {space_id: Number(space), app_id: Number(app)});
  SET.selMsg = r.ok ? "已儲存到 .env。" : (r.data.error || "儲存失敗。");
  SET.auth = null;
  await refreshSettings();
  onLoginChanged();
}

// The MCP Servers and API tools of this Space, and whether each authorization still works.
// The server checks each one on the platform, so this takes a few seconds.
// "重新檢查" calls this again after the student authorized in the platform.
async function loadAuth(btn){
  if (btn){ btn.disabled = true; btn.textContent = "檢查中…"; }
  SET.revoke = null; SET.revokeMsg = "";
  const r = await getJSON("/api/oauth_links");
  if (r.status === 401) return handleAuthFail(r);
  SET.auth = r.ok ? r.data : {error: r.data.error || "讀不到要授權的工具。"};
  renderSettings();
}

// The first click on 撤銷授權 only asks. key null = 取消.
function askRevoke(key){
  if (SET.revoke && SET.revoke.busy) return;
  SET.revoke = key ? {key, busy: false} : null; SET.revokeMsg = "";
  renderSettings();
}

// Revoke one authorization on the platform, then check every tool again.
async function doRevoke(kind, id){
  SET.revoke = {key: `${kind}:${id}`, busy: true}; renderSettings();
  const r = await postJSON("/api/oauth_revoke", {kind, id});
  SET.revoke = null;
  if (r.status === 401) return handleAuthFail(r);
  SET.revokeMsg = r.ok ? "" : (r.data.error || "撤銷授權失敗。");
  if (r.ok){ SET.auth = null; renderSettings(); await loadAuth(); }
  else renderSettings();
}

async function doTest(){
  SET.testState = "running"; SET.testText = ""; SET.testErr = "";
  renderSettings();
  let failed = false;
  await streamChat({message: "請用一句話介紹你自己", test: true}, ev => {
    if (ev.delta){ SET.testText += ev.delta; renderSettings(); }
    if (ev.error){ failed = true; SET.testErr = ev.error; if (ev.code === "auth") resetLoginData(); }
  });
  SET.testState = failed || !SET.testText ? "err" : "ok";
  if (!failed && !SET.testText) SET.testErr = "agent 沒有回覆文字。請檢查 agent 的設定。";
  await refreshSettings();
  checkStage();
}
