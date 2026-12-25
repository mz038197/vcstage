// 連結 of vans-mcp for PEAS (docs/adr/0014): the row in step 3 of the 連線設定. The key never comes to this page.
// The student agrees in another tab. When the key comes, stops or goes away, VCStage sends agents-change, and
// projectFilesChanged() reads the state again.

const LINK = {now: null,   // the last /api/router-link answer: {state, closed}, or {error}; null = not read yet
              asked: 0,    // the number of the newest question
              checking: false,
              busy: "",    // "link" or "revoke" while VCStage works
              sure: false,   // 撤銷 was clicked once
              page: "",    // the page of the router, when the browser did not open the tab
              waits: false,   // the student is in the other tab
              msg: "", done: ""};   // why the last click did not work, and what 撤銷 did

async function loadRouterLink(){
  if (!STATUS || STATUS.mock || !sourceHas("router_link") || sourceIsClosed()) return;
  const mine = ++LINK.asked;
  LINK.checking = true;
  renderSettings();
  const r = await getJSON("/api/router-link");
  if (mine !== LINK.asked) return;
  LINK.checking = false;
  const before = LINK.now?.state;
  LINK.now = r.ok ? r.data : {error: r.data.error || "讀不到連結的狀態。"};
  if (LINK.now.state === "ok" && before !== "ok") Object.assign(LINK, {waits: false, page: "", msg: "", done: ""});   // a new key
  if (LINK.now.state !== "ok") LINK.sure = false;
  renderSettings();
}

function routerLinkStep(){
  const title = "授權 MCP 工具", l = LINK.now;
  if (!l) return stepCard(3, title, `<p class="meta">檢查授權中&hellip;</p>`);
  const tool = LINK.checking ? `<span class="meta">檢查中…</span>` : "";
  if (l.error) return stepCard(3, title, `<p class="msgline err">${esc(l.error)}</p>
    <p class="msgline meta">關掉連線設定再打開，就會再檢查一次。</p>`, {tool});
  const st = AUTH_STATE[l.state], canLink = l.state === "none" || l.state === "expired";
  const body = `<div class="authgrp"><div class="authh">MCP 工具</div><ul class="authlist"><li>${light("router-link", st.look, st.say)}<span
      class="authname">vans-mcp</span>${canLink ? routerLinkButton(l) : routerRevokeButtons()}</li></ul></div>
    ${l.state === "expired" ? `<div class="note">課堂金鑰不能用了，可能已經下課。上課時請重新按「連結」。</div>` : ""}
    ${l.state === "unknown" ? `<p class="msgline meta">現在問不到 router，所以不知道金鑰能不能用。請檢查網路。</p>` : ""}
    ${canLink && l.closed ? `<div class="note">${esc(l.closed)}</div>` : ""}
    ${canLink && !l.closed ? routerLinkHelp(l) : ""}
    ${LINK.done ? `<p class="msgline meta" role="status">${LINK.done}</p>` : ""}
    ${LINK.msg ? `<div class="msgline err" role="alert">${esc(LINK.msg)}</div>` : ""}`;
  return stepCard(3, title, body, {ok: l.state === "ok", tool});
}

function routerLinkHelp(l){
  if (LINK.page) return `<p class="msgline">瀏覽器沒有打開新分頁。請按 <a class="authgo" href="${esc(LINK.page)}" target="_blank" rel="noopener">打開連結頁</a></p>`;
  if (LINK.waits) return `<p class="msgline meta" role="status">請在新分頁完成。好了以後，這裡會變成綠燈。沒做完就關掉的話，再按一次「連結」。</p>`;
  return l.state === "none" ? `<p class="msgline meta">按「連結」，在瀏覽器輸入老師的邀請碼。</p>` : "";
}

function routerLinkButton(l){
  if (l.closed) return "";
  return `<button class="authgo" aria-label="連結 vans-mcp" onclick="linkRouter()" ${LINK.busy ? "disabled" : ""}>連結</button>`;
}

function routerRevokeButtons(){
  if (LINK.busy === "revoke") return `<button class="authrevoke" disabled>撤銷中…</button>`;
  if (!LINK.sure) return `<button class="authrevoke" aria-label="撤銷 vans-mcp" onclick="askRouterRevoke(true)">撤銷</button>`;
  return `<button class="authrevoke sure" onclick="revokeRouter()">確定撤銷？</button>
       <button class="authrevoke" onclick="askRouterRevoke(false)">取消</button>`;
}

// The tab opens in the click itself, because a browser can block a tab that opens later (linkAgain in settings.js).
async function linkRouter(){
  if (LINK.busy) return;
  const tab = window.open("", "_blank");
  if (tab){ tab.opener = null; tab.document.body.textContent = "正在打開連結頁…"; }
  Object.assign(LINK, {busy: "link", page: "", waits: false, msg: "", done: ""});
  renderSettings();
  const r = await postJSON("/api/router-link/start");
  LINK.busy = "";
  if (r.ok){
    LINK.waits = true;
    if (tab) tab.location.replace(r.data.url); else LINK.page = r.data.url;
  } else {
    tab?.close();
    LINK.msg = r.data.error || "沒有打開連結頁。請再按一次「連結」。";
  }
  renderSettings();
}

function askRouterRevoke(sure){
  Object.assign(LINK, {sure, msg: ""});
  renderSettings();
}

async function revokeRouter(){
  if (LINK.busy) return;
  Object.assign(LINK, {busy: "revoke", sure: false, msg: ""});
  renderSettings();
  const r = await postJSON("/api/router-link/revoke");
  LINK.busy = "";
  if (r.ok) Object.assign(LINK, {now: {...LINK.now, state: "none"}, waits: false,
                                 done: "已刪掉這台電腦上的金鑰。金鑰本身最晚到下課才會停用。"});
  else LINK.msg = r.data.error || "撤銷失敗，請再試一次。";
  await loadRouterLink();
}
