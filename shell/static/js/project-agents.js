// Reads the list of step 2 (agent-list.js): first from the files, then with what the platform says. settings.js holds SET.

// Two agents with the same name show their numbers, in the list and in the menu of the chat (docs/design/make-agent.md,
// sections 3.3 and 7.8). It gives HTML.
function numberOf(a){
  const text = numberText(a);
  return text ? ` <span class="no">${text}</span>` : "";
}
// The same without HTML around it, for an aria-label.
function numberText(a){
  const all = [...(SET.project || []), ...PARTNER.agents, ...(PARTNER.partner ? [PARTNER.partner] : [])];
  const isTwo = isNumber(a.agent_id) && all.some(other => other.name === a.name && isNumber(other.agent_id) && other.agent_id !== a.agent_id);
  return isTwo ? `編號 ${esc(a.agent_id)}` : "";
}
const isNumber = value => typeof value === "number";   // an old 名單 has no number of the agent

async function copyForAgent(button, text){
  const label = button.dataset.label ??= button.textContent;   // a second click comes while the button says 已複製
  const copied = await copyText(text);
  clearTimeout(button.backAgain);
  button.textContent = copied ? "已複製" : "複製不了，請自己選取文字";
  button.backAgain = setTimeout(() => { button.textContent = label; }, 2000);
}

// Read the list again. Call it after each change of an agent.
let PROJECT_READ = 0;   // only the newest read may show its answer
let PROJECT_CHECK = null;   // the last question to the platform
// query: "" uses the answers that VCStage has. "?opened=1" and "?again=1": server.py, check_project_agents.
async function loadProjectAgents(query = ""){
  if (!sourceHas("agent_list")) return;
  const read = ++PROJECT_READ, isOld = () => read !== PROJECT_READ;
  SET.reading = true;
  const files = await getJSON("/api/project-agents");
  if (isOld()) return;
  if (files.ok){ takeFiles(files.data); followNewRow(); }
  const asksPlatform = files.ok && !files.data.error && !!STATUS && STATUS.logged_in;
  if (!asksPlatform || !SET.noAnswer){   // the sentence about the platform stays until the new answer
    SET.projectNote = files.data.error || (files.ok ? "" : "讀不到清單。");
    SET.projectDetails = files.data.details || null;
  }
  if (!asksPlatform){
    SET.reading = SET.noAnswer = false; SET.limits = [];
    return showList();
  }
  renderProjectAgents();
  PROJECT_CHECK = getJSON("/api/project-agents/check" + query);
  const checked = await PROJECT_CHECK;
  if (isOld()) return;
  SET.reading = false;
  if (checked.status === 401) return handleAuthFail(checked);
  SET.checked = true;
  SET.noAnswer = !checked.ok || checked.data.no_answer;
  if (checked.ok) takeAnswer(checked.data);
  else SET.project = (SET.project || []).map(a => ({...a, agent_state: null}));
  SET.projectNote = checked.ok ? checked.data.note || "" : "現在讀不到。";
  SET.projectDetails = checked.data.details || null;
  sayNewStates();
  showList();
  renderWhoBar(); loadPartnerTools();
  if (PARTNER_GONE && !SENDING) syncChatLog();   // it lists who can take over
}

function takeFiles({agents, window, pages, needed}){
  // What the platform said about a row stays until the new answer, so the row does not change two times.
  SET.project = agents.map(withPlatformAnswer);
  Object.assign(SET, {projectFiles: agents, window, pages});
  followNeed(needed);
}

function takeAnswer({agents, window, pages, limits, needed}){
  Object.assign(SET, {project: agents, window, pages, limits});
  followNeed(needed);
}

function showList(){
  renderProjectAgents();
  goToRow();
}

// agents-change of the stage events: a file of the agents changed, or a page asks another agent now.
// The platform gets almost no question: VCStage has its answers. When it did not answer, VCStage does not ask it again here.
async function projectFilesChanged(){
  if (LOCAL_URL || !STATUS) return;
  readGoneAgain();
  await syncAgent();   // the 聊天對象 can be another one
  if (!SETTINGS_OPEN || !STATUS) return;   // openSettings() reads the list again
  if (!sourceHas("tool_links")) loadRouterLink();
  const read = PROJECT_READ;
  await PROJECT_CHECK;
  if (read !== PROJECT_READ) return;   // a newer read has the new files
  if (!SET.noAnswer) await loadProjectAgents();
  else {
    const files = await getJSON("/api/project-agents");
    if (read !== PROJECT_READ || !files.ok) return;
    takeFiles(files.data);
    showList();   // also while the student types in the search field
  }
  renderSettings();
}

const PAGE_FIELDS = ["pages", "unnamed_pages", "maybe_pages", "unloaded_files", "rename"];
const withoutPages = row => JSON.stringify(Object.entries(row).filter(([field]) => !PAGE_FIELDS.includes(field)));

// The files do not know the light. When they say something new about a row, its light stays until the platform answered.
function withPlatformAnswer(row){
  if (!sourceHas("login")) return row;   // PEAS: the files know the light
  const isSame = other => rowKey(other) === rowKey(row);
  const before = SET.projectFiles.find(isSame), shown = (SET.project || []).find(isSame);
  if (!before || !shown) return row;
  if (withoutPages(before) !== withoutPages(row)) return {...row, agent_state: shown.agent_state};
  return {...shown, ...Object.fromEntries(PAGE_FIELDS.map(field => [field, row[field]]))};
}
