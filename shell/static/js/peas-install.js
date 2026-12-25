// The packages of PEAS in step 1 of the 連線設定 (docs/adr/0014, shell/peas_install.py). The backend installs them, and it
// changes the source when they are ready. STATUS.source.install: {state, text}, or null when there is nothing to install.
// state: ready | needed | running | failed

const INSTALL_EVERY_MS = 1000;   // how often the screen asks during an installation
let INSTALL_TIMER = null, INSTALL_SHOWN = null;   // INSTALL_SHOWN: the state that step 1 shows now

const installOf = () => STATUS?.source?.install || null;
const isInstalling = () => installOf()?.state === "running";
// The project uses PEAS, for example from git, and this computer does not have the packages.
const lacksPeas = () => sourceId() === "peas" && !!installOf() && installOf().state !== "ready";

// During the installation the student can only choose Agent Builder.
const waitsForInstall = id => id === "peas" && isInstalling();

function installText(){
  const {state, text} = installOf();
  if (state === "running") return `${text}${sourceId() === "peas" ? "" : "。裝好後會換成 PEAS，現在可以繼續聊天。"}`;
  return state === "needed" && sourceId() !== "peas" ? "第一次選 PEAS 時要下載套件。需要網路，要等幾分鐘。" : text;
}

function installNote(){
  const now = installOf();
  INSTALL_SHOWN = now && now.state;
  if (!now || now.state === "ready") return "";
  const look = {running: "note", failed: "msgline err", needed: lacksPeas() ? "note" : "small"}[now.state];
  const button = now.state === "failed" ? "再試一次" : lacksPeas() ? "安裝 PEAS" : "";
  return `<p class="${look}" id="peas-install" role="status">${esc(installText())}</p>`
    + (button && now.state !== "running" ? `<div class="row" style="margin-top:10px"><button type="button" class="save" id="b-peas-install"
      onclick="chooseSource('peas')" ${SOURCE_BUSY || SENDING ? "disabled" : ""}>${button}</button></div>` : "");
}

// After each /api/status. Only the text changes each second: a new step 1 would take away what the student types there.
function followInstall(){
  if (isInstalling()) INSTALL_TIMER ??= setTimeout(() => { INSTALL_TIMER = null; loadStatus(); }, INSTALL_EVERY_MS);
  if (!SETTINGS_OPEN || !STATUS) return;
  if (installOf()?.state !== INSTALL_SHOWN && (installOf() || INSTALL_SHOWN)) return renderSettings();
  const line = document.getElementById("peas-install");
  if (line && isInstalling()) line.textContent = installText();
}
