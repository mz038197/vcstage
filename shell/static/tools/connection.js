// 工具連線 in the title row: the light, the button 測試連線, and what to check after a failed test.
// "unused": the agent 來源 is PEAS and 我的工具 works, so there is nothing to show (docs/adr/0014).

const CONNECTION_EVERY_MS = 2000;
const CONNECTION_TEXT = {off: ["offline", "沒有啟動"], waiting: ["setup", "還沒接通"], connected: ["ok", "已接通"],
  unused: ["", ""]};

let CONNECTION = null;        // the last /api/connection answer; null = no answer yet
let CONNECTION_ASKED = 0;     // the number of the newest question, so that a late answer cannot replace a newer one
let TESTING = false;
let TEST_PROBLEM = "";        // why the last test gave no result

async function refreshConnection(){
  if (TESTING || document.hidden) return;
  const asked = ++CONNECTION_ASKED;
  const r = await getJSON("/api/connection");
  if (r.ok && asked === CONNECTION_ASKED) showConnection(r.data);   // when VCStage is gone, page.js says so
}

async function testConnection(){
  const button = document.getElementById("connection-test");
  TESTING = true; TEST_PROBLEM = ""; CONNECTION_ASKED++;
  showConnection(CONNECTION);
  const r = await postJSON("/api/connection/test");
  TESTING = false;
  if (r.ok && r.data.ok) showConnection(r.data);
  else {
    TEST_PROBLEM = r.data.message || r.data.error || `VCStage 回覆了錯誤（HTTP ${r.status}）。`;
    showConnection(CONNECTION);
    await refreshConnection();
  }
  if (document.activeElement === document.body) button.focus();   // a disabled button loses the keyboard focus
}

function showConnection(connection){
  CONNECTION = connection;
  const [dot, text] = CONNECTION_TEXT[connection.state], off = connection.state === "off", unused = connection.state === "unused";
  if (unused) TEST_PROBLEM = "";
  document.getElementById("connection").hidden = unused;
  document.getElementById("connection-dot").className = "dot " + dot;
  setText("connection-state", text);
  const button = document.getElementById("connection-test");
  button.hidden = off;
  button.disabled = TESTING || !!connection.cannot_test;
  button.textContent = TESTING ? "測試中…" : "測試連線";
  setText("connection-why", off ? connection.message : TESTING ? `正在請${connection.partner ? `「${connection.partner}」` : " agent "}看一次工具清單。` : connection.cannot_test
    || (connection.partner ? `會請「${connection.partner}」試一次` : ""));
  setText("connection-problem", TEST_PROBLEM);
  const checks = TESTING ? [] : connection.checks, box = document.getElementById("connection-checks");
  const now = checks.join("\n");
  if ((box.dataset.checks || "") === now) return;   // a screen reader reads each change
  box.dataset.checks = now;
  box.hidden = !checks.length;
  box.replaceChildren(...(checks.length ? [
    el("p", {}, "這次測試沒有接通。請檢查："), el("ul", {}, ...checks.map(check => el("li", {}, check)))] : []));
}

// Only a real change: a screen reader reads each change of a status text.
function setText(id, text){
  const box = document.getElementById(id);
  if (box.textContent !== (text || "")) box.textContent = text || "";
  box.hidden = !text;
}

document.getElementById("connection-test").onclick = testConnection;
refreshConnection();
setInterval(refreshConnection, CONNECTION_EVERY_MS);
document.addEventListener("visibilitychange", refreshConnection);
