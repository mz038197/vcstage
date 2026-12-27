// The 確認視窗: what all windows share. The address says what to do and to which agent: #do=create, or
// #do=edit&file=agent_k3f9, or #do=connect&name=…&agent_id=88 (agent_work.Asked). In 模擬模式 it also has &mock=1: the window then says that nothing is real.
// Each text of the platform or of a file is only text: use el() of tools/dom.js, never innerHTML.
//
// The backend gives a plan: which window to show, and a plan_id. send() answers it with the choice of the student.
// Each window has its own file. It puts itself in WINDOWS under the name that plan.window has:
//   prepare(plan, before)   optional: make the form. before: what kept() had. A text is why the window cannot open
//   open(failure, why)      show it. failure: the result that did not work, when the words can still change.
//                           why: something changed since the last window, so the student looks again
//   done(result)            show that it worked
//   heading()               the title before and during the work
//   go, working             the text of the main button, and what the window says during the work
//   cannot                  the title when there is no plan
//   showsForm               optional: the form stays under a failure after the words are saved
//   noForm                  optional: the window does not show the form during the work
//   wide, stays             optional: a wide window, and one that stays open after a failure with no 再試一次
//   sameAs(plan)            optional: the plan was too old. Can the same press answer this new plan?
//   failed(result)          optional: the title when the work did not end
//   looks                   optional: it opens also while the work of another window runs
//   inPlace                 optional: the window stays as it is during its work. open() also draws it while working is true,
//                           after(result) gets each result, and moved(plan) a newer plan that is not sameAs
//   leaving(then)           optional: the question about changes that are not saved. then() goes on

const WINDOWS = {};
const WIN = document.getElementById("win");
const asked = new URLSearchParams(location.hash.slice(1));
tell("now" + location.hash);   // 接回去 and 繼續刪除 change it (openOther), and F5 must open the same window
const DO = asked.get("do") || "", FILE = asked.get("file");
const NUMBER = asked.get("agent_id");
const ASKED = {name: asked.get("name") || undefined, agent_id: NUMBER ? Number(NUMBER) : undefined, want: asked.get("want") || undefined,
               app_id: Number(asked.get("app_id")) || undefined};
const MOCK = asked.has("mock");
const BY_AGENT = asked.has("agent");   // the Coding Agent asked for this window
const REQUEST = Number(asked.get("agent")) || null;   // the number of what it asked (agent_command.WindowRequests)
const FROM_PAGE = asked.has("page");   // the student came from 「這個網頁需要…」
const KEEP = "agent-window";   // what the student sent, for F5. It goes away when the window closes
const LOST = "lost";           // the code when VCStage itself did not answer

let PLAN = null;      // the plan that the next press answers
let withoutOld = false;   // the student goes on without the agent of an old project (askWithoutOld)
let current = null;   // the window of WINDOWS that shows
let form = null;      // from makeForm(); null for a window with no fields
let file = FILE;      // the Agent 設定 of this work, when it is written
let saved = false;    // the words are in the project, so only 再試一次 is left
let name = "";
let working = false;
let sender = null;    // the window of the last press: it shows that it worked, also after F5
let shown = null;     // the arguments of the last show(), to come back from the question
let asking = false;
let lost = false;     // VCStage did not answer, so the work can still run
let request = null;   // the name of what the window sent last, to find its answer again
let pressed = null;   // the body of the last press, to send it again with a new plan

// The only thing that the window tells VCStage. word: pressed, done, close, chat, checked (after it looked at the health of
// an agent), step3#… (close, and go to this MCP in step 3), or now#… (its address, at each start).
function tell(word){ parent.postMessage(`agent-window:${word}`, "*"); }

async function leave(word = "close"){
  sessionStorage.removeItem(KEEP);
  if (REQUEST) await api("POST", "/window/cancel", {agent: REQUEST});   // the backend knows if the student chose already
  tell(word);
}

function button(label, onclick, kind = "ghost"){   // kind: ghost, main or danger
  return el("button", {class: kind === "main" ? "save" : `save ${kind}`, type: "button", onclick}, label);
}

// parts and buttons are elements. top: elements above the title. focus: the element that gets the focus.
// layout(head, parts, foot): for a large window. It gives the elements of the window, with the title where it wants it.
function show(title, parts, buttons, {hint = "", focus = null, role = "dialog", top = [], layout = null, wide = false} = {}){
  if (role === "dialog") shown = [title, parts, buttons, {hint, focus, top, layout, wide}];
  WIN.setAttribute("role", role);
  WIN.classList.toggle("wide", role === "dialog" && (wide || !!current && !!current.wide || !!form && parts.includes(form.element)));
  const tiny = el("p", {id: "hint", role: "status"}, hint);
  const mock = MOCK ? [el("p", {class: "mock"}, PLAN && PLAN.agent && PLAN.agent.docs
    ? "模擬模式：不會真的改 agent。參考資料會真的加和刪除。" : "模擬模式：不會真的建立，也不會改檔案。")] : [];
  const head = [...top, el("h1", {id: "title"}, title), ...mock], foot = el("div", {class: "foot"}, tiny, ...buttons);
  WIN.classList.toggle("large", !!layout);
  WIN.replaceChildren(...(layout ? layout(head, parts, foot) : [...head, ...parts, foot]));
  (focus || WIN).focus();
}

// Another window in this frame. ask: its address, with the names of agent_work.Asked. The student still has to press there.
function openOther(ask){
  sessionStorage.removeItem(KEEP);
  location.hash = new URLSearchParams({...ask, ...(MOCK ? {mock: 1} : {})});
  location.reload();
}

const main = text => el("p", {class: "main"}, text);

// ---------- close
function askClose(){
  if (working) return;   // the work goes on, and the student sees how it ends
  if (asking) return goBack();
  if (current === WINDOWS.ask && PLAN && !saved) return current.cancel();
  if (EDITED && isTyping() && current !== WINDOWS.edit) return backToEdit();
  if (!form || saved || !form.changed()) return leave();
  if (current.leaving) return current.leaving(() => leave());
  askFirst("你改的還沒有儲存。要關掉嗎？", () => leave());
}

// then: what happens when the student does not want the changes any more.
function askFirst(question, then){
  asking = true;
  const back = button("回去繼續改", goBack);
  show(question, [], [back, button("不要了", () => { asking = false; then(); }, "danger")], {focus: back, role: "alertdialog"});
}

function goBack(){
  asking = false;
  show(...shown);
  if (form && form.onType) form.onType();   // the hint for the words of now
}

// ---------- the press of the student
// body: {choice}, and for some choices fields, space_id, agent_id or changes.
async function send(body){
  if (lost && await foundLost()) return;
  pressed = body;
  sender = current;
  request = Date.now().toString(36) + Math.random().toString(36).slice(2);
  sessionStorage.setItem(KEEP, JSON.stringify({do: DO, file: FILE, asked: ASKED, without_old: withoutOld, request, name, fields: body.fields || kept().fields,
    ...(current.inPlace ? {changes: body.changes, plan: PLAN} : {}),
    space_id: body.space_id ?? kept().space_id, from: (isTyping() && EDITED || PLAN).fields || kept().from, window: windowName(current)}));
  showWorking();
  if (REQUEST) tell("pressed");   // before the backend tells the other tabs to close theirs
  finish(await ask("POST", "/window/answer", {...body, plan_id: PLAN.plan_id, request, ...(REQUEST ? {agent: REQUEST} : {})}));
}

// VCStage did not answer the last press. Send it again only when VCStage did not get it.
async function foundLost(){
  const now = await lookFor(request);
  if (now.code === LOST) finish(now);
  else if (now.request) follow(now);
  else lost = false;
  return lost || !!now.request;
}

const windowName = one => Object.keys(WINDOWS).find(key => WINDOWS[key] === one);

function kept(){
  const found = JSON.parse(sessionStorage.getItem(KEEP) || "{}");
  const same = JSON.stringify(found.asked || {}) === JSON.stringify(ASKED);
  return found.do === DO && found.file === FILE && same ? found : {};
}

function showWorking(){
  working = true;
  if (form) form.lock(true);
  if (current.inPlace && PLAN) return current.open();
  const buttons = [button("取消", askClose), button(current.go, () => {}, "main")];
  for (const one of buttons) one.disabled = true;
  show(current.heading(), form && !current.wide && !current.noForm && (!saved || current.showsForm) ? [form.element] : [], buttons, {hint: current.working});
}

// The agent of an old project does not work any more (docs/design/make-agent.md, section 11.1). 繼續 goes on without it.
function askWithoutOld(question){
  const cancel = button("取消", askClose);
  show(question.message, [], [cancel, button("繼續", () => { withoutOld = true; openNext(); }, "main")], {focus: cancel});
}

async function askPlan(what, agent){
  const plan = await ask("POST", "/window/plan", {do: what, file: agent, ...ASKED, without_old: withoutOld});
  if (plan.agent) tell("checked");   // VCStage looked at its health, so the list can show another light now
  return plan;
}

// The words are saved, or the work was half done: 再試一次 starts with a new plan of the same file.
async function goOn(){
  if (lost && await foundLost()) return;
  showWorking();
  const plan = await askPlan("send", file);
  if (!plan.ok) return finish(plan);
  PLAN = plan;
  if (["continue", "connect"].includes(plan.window)) return send({choice: "go_on"});   // the student just pressed the same button
  working = false;
  current = WINDOWS[plan.window];
  openWindow(kept());
}

// The student chose, and the window of the same button comes next.
function openNext(){
  saved = false;   // the words of 修改 are not saved yet
  sessionStorage.setItem(KEEP, JSON.stringify({do: DO, file: FILE, asked: ASKED, without_old: withoutOld}));
  begin();
}

// The window was open too long, or VCStage started again. The words stay.
async function renew(){
  const plan = await askPlan(DO, FILE);
  if (!plan.ok) return finish(plan);
  if (DO === "connect" && !(current === WINDOWS[plan.window] && current.sameAs(plan))) return startAgain();   // ask again
  const isOther = PLAN.source !== plan.source;   // another agent 來源 since then: the press was not for this one
  if (isOther) form = null;   // the new form gets the words
  if (!isOther && current.sameAs && current.sameAs(plan)){
    PLAN = plan;
    return send(pressed);
  }
  working = false;
  if (form) form.lock(false);
  if (current.inPlace) return current.moved(plan);
  openPlan(plan, "這個視窗開太久了，內容已經改過。請再看一次。");
}

const lookFor = name => ask("GET", "/window/work" + (name ? "?request=" + encodeURIComponent(name) : ""));

// After F5, or when VCStage did not answer: look until the work ends. now: what lookFor() gave.
// With now.request it is the work of this window. Without it, it is the work of another one.
async function follow(now){
  const mine = now.request ? request : null;
  if (!(mine && now.request.answer)){
    if (now.running && now.running.name) name = now.running.name;
    showWorking();
  }
  while (mine ? now.request && !now.request.answer : now.running){
    await new Promise(done => setTimeout(done, 1000));
    now = await lookFor(mine);
    if (now.code === LOST) return finish(now);
  }
  finish((mine ? now.request && now.request.answer : now.last) || noAnswer());
}

// The end of the title when the agent works. VCStage does not ask the question of the page again. When the agent got
// another name than the page wrote, the page still cannot ask it.
const nowAsk = result => FROM_PAGE && (!ASKED.name || result.name === ASKED.name)
  ? "。請回到網頁，再按一次。" : "，現在可以找它。";

// ---------- the result
function finish(result){
  if (result.code === "plan_old" && pressed && !saved) return renew();
  working = false;
  lost = result.code === LOST;
  if (form) form.lock(lost);   // 再試一次 must be for the same words
  if (result.name) name = result.name;
  if (result.file) file = result.file;
  if (result.ok || result.saved || DO === "create" && result.file) saved = true;
  if (!lost){
    sessionStorage.setItem(KEEP, JSON.stringify({...kept(), do: DO, file: FILE, asked: ASKED, name, window: windowName(sender || current), result}));
    tell("done");   // the list in VCStage can be different now, also after a failure
  }
  if (current.inPlace && PLAN){
    saved = false;   // the student can change it again
    return current.after(result);
  }
  if (result.ok) return (sender || current).done(result);
  if (result.code === "old_agent_gone") return askWithoutOld(result);
  if (result.plan) return openPlan(result.plan, result.message);
  if (isTyping() || PLAN && current.stays && !result.retry) return current.open(result);
  showFailure(result, saved || DO === "send" ? goOn : startAgain);
}

// The words cannot change here: they are saved, or there is no form.
function showFailure(result, retry){
  if (form) form.lock(true);
  const close = button("關閉", askClose);
  const again = button("再試一次", retry, "main");
  const title = !name || !result.kind ? current.cannot : current.failed ? current.failed(result) : result.kind === "update" ? `「${name}」還沒更新好` : `「${name}」還沒有建立`;
  show(title, [...(form && current.showsForm ? [form.element] : []),
               ...(result.no_model ? noModel(result.no_model) : result.saved ? [main(result.message), ...details(result.details)] : [failedBox(result)])],
       result.retry ? [close, again] : [close], {focus: close});
}

// Only the teacher can help. The student needs the number of the Space, and what to press after that.
const NO_MODEL = "這個 Space 還沒有設定模型，請告訴老師。";
const afterTeacher = ({unchanged, button}) => [
  el("p", {}, unchanged ? "專案裡的 Agent 設定沒有改變。" : "Agent 設定已經存進專案。", el("br"), `老師設定好以後，請再按一次「${button}」。`)];

function noModel(help){
  return [main(NO_MODEL), el("dl", {class: "review"}, el("div", {}, el("dt", {}, "Space"), el("dd", {}, help.space))),
          ...afterTeacher(help)];
}

function failedBox(result){
  if (result.no_model) return el("div", {class: "failed", role: "alert"}, el("p", {}, NO_MODEL),
                                 el("p", {}, `Space：${result.no_model.space}`), ...afterTeacher(result.no_model));
  return el("div", {class: "failed", role: "alert"}, el("p", {}, result.message || "VCStage 出錯了。請再按一次。"),
            ...details(result.details));
}

// 詳細內容, as detailsBox() of js/util.js. That one needs a script in the HTML, and the CSP of the window refuses it.
function details(given){
  if (!given) return [];
  const status = given.status ?? (given.error_type ? "" : "沒有回答");
  const lines = [["步驟", given.step], ["狀態碼", status], ["錯誤種類", given.error_type], ["平台的文字", given.platform_says],
                 ["少了的設定", given.missing]];   // their names on the platform (shell/agent_save.py)
  return [el("details", {class: "platform-details"}, el("summary", {}, "詳細內容"),
    el("dl", {}, ...lines.filter(([, text]) => text).flatMap(([label, text]) => [el("dt", {}, label), el("dd", {}, String(text))])))];
}

// ---------- VCStage
function noAnswer(){
  return {ok: false, code: LOST, message: "VCStage 沒有回答。請確認終端機裡的程式還在執行，再按一次。", details: null, retry: true, file: null};
}

async function ask(method, path, body){
  const answer = await api(method, path, body);
  return answer.ok ? answer.data : answer.data.code ? answer.data : noAnswer();
}

function startAgain(){
  sessionStorage.setItem(KEEP, JSON.stringify({...kept(), do: DO, file: FILE, asked: ASKED, request: null, result: null}));
  begin();
}

function openWindow(before, why){
  const problem = current.prepare && current.prepare(PLAN, before);
  return problem ? showFailure({message: problem, retry: true}, startAgain) : current.open(null, why);
}

async function begin(){
  const before = kept();
  name = before.name || "";
  withoutOld = !!before.without_old;
  working = false;
  current = WINDOWS[before.window] || WINDOWS[DO] || WINDOWS.continue;
  show("請等一下…", [], [button("取消", askClose)]);
  const plan = await askPlan(DO, FILE);
  request = before.request || null;
  sender = WINDOWS[before.window] || null;
  const looks = current.looks && !request;
  const now = before.result || looks ? null : await lookFor(request);
  if (now && now.code === LOST) return showFailure(now, startAgain);
  if (plan.ok){
    PLAN = plan;
    current = WINDOWS[plan.window];
    if (plan.name) name = plan.name;
  }
  if (before.result || now && (now.request || now.running)){   // F5: the work runs, or the student did not close its result yet
    if (plan.ok && current.prepare) current.prepare(plan, before);
    return before.result ? finish(before.result) : follow(now);
  }
  if (plan.code === "old_agent_gone") return askWithoutOld(plan);
  if (!plan.ok) return showFailure(plan, startAgain);
  openWindow(before);
}

// ---------- the keyboard: Esc is 取消, and Tab stays in the window
document.addEventListener("keydown", event => {
  if (event.isComposing) return;
  if (event.key === "Escape"){
    event.preventDefault();
    askClose();
  }
  if (event.key !== "Tab") return;
  const stops = [...WIN.querySelectorAll("input, textarea, select, button, summary, [tabindex='0']")].filter(one => !one.disabled);
  const at = document.activeElement, end = event.shiftKey ? stops[0] : stops.at(-1);
  if (stops.length && at !== end && WIN.contains(at) && at !== WIN) return;
  event.preventDefault();
  (event.shiftKey ? stops.at(-1) : stops[0] || WIN)?.focus();
});

document.addEventListener("DOMContentLoaded", begin);   // after the files of the windows
