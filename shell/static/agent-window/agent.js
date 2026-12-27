// The window of one agent (VC-503). On the left: who it is, how it is, and which pages use it. On the right: what is in it.
// plan.agent comes from shell/agent_details.py. Each button of it has the address of its own window, which opens in this
// frame. Something that is not in the Space has no right side (agent.type is null).
//
// 儲存 sends only the settings that the student changed: {tools: …, model: …}. A setting is one maker in SETTINGS. The object that it
// makes has: element, lock(on), changed(), changes() for the backend and for take(changes) of a newer one, start(): all its values
// when the window opened, and sides(mine, before): two lists of elements, or null when nothing is different. mine: the
// changes() of the older one. before: its start(). What only somebody else changed has the version of the platform on both
// sides. split(mine): [what the student can still choose here, what not], each as changes(), or null. tell(mine): a text for
// each of these changes of its own. A setting that nobody understands has only its element. The 參考資料 have only element
// and lock(on). lacks() is optional: why the change of now cannot be saved yet. canChange: can the student change it?
const whereItIs = plan => inPeas(plan) ? "專案裡" : "平台上";   // PEAS has no platform
const NOT_READ = "VCStage 現在讀不到它，所以不知道它好不好。請等一下再試一次。";

// null: this agent does not have the setting. A PEAS agent has settings of its own (peas-model.js, peas-docs.js and peas-tools.js)
const SETTINGS = {model: a => a.model && (a.model.open ? makePeasModel : makeModel)(a.model),
                  docs: a => a.docs && makePeasDocs(a.docs),
                  tools: a => a.tools && (a.tools.peas ? makePeasTools : makeTicks)(a.tools)};

// All settings of one agent, or null when it has none that the student can change. typed: {tools: …}, from before F5.
function makeSettings(a, typed = {}){
  const made = Object.entries(SETTINGS).map(([key, make]) => [key, make(a)]).filter(([, part]) => part);
  const parts = Object.fromEntries(made.filter(([, part]) => part.sides));   // also one that only shows what somebody else changed
  const all = Object.values(parts);
  if (!all.some(part => part.canChange)) return null;
  const settings = {
    parts,
    elements: made.map(([, part]) => part.element),
    onType: null,
    lock: on => made.forEach(([, part]) => part.lock && part.lock(on)),
    changed: () => all.some(part => part.changed()),
    lacks: () => all.map(part => part.changed() && part.lacks ? part.lacks() : "").find(Boolean) || "",
    changes: () => Object.fromEntries(Object.entries(parts).filter(([, part]) => part.changed()).map(([key, part]) => [key, part.changes()])),
    start: () => Object.fromEntries(Object.entries(parts).map(([key, part]) => [key, part.start()])),
    tell: mine => Object.keys(parts).filter(key => mine[key]).flatMap(key => parts[key].tell(mine[key])).join("；"),
    take: values => { for (const key in parts) if (values[key]) parts[key].take(values[key]); },
    sides: (mine, before = {}) => Object.keys(parts).map(key => (mine[key] || before[key]) && parts[key].sides(mine[key], before[key])).filter(Boolean),
  };
  for (const part of all) part.onChange = () => settings.onType && settings.onType();
  if (parts.tools) parts.tools.onAuthorize = id => goFrom(() => leave(`step3#${id}`));
  settings.take(typed);
  return settings;
}

// The changes of an older window: {possible, gone}. next: the settings of now, or null.
function sortChanges(next, mine){
  const possible = {}, gone = {};
  for (const key in mine){
    const part = next && next.parts[key], [can, cannot] = part ? part.split(mine[key]) : [null, mine[key]];
    if (can) possible[key] = can;
    if (cannot) gone[key] = cannot;
  }
  return {possible, gone};
}

let SAID = null;   // how the last save ended: {text, bad, notes, details}
let THEN = null;   // where the student goes after this save, or null: the window stays

WINDOWS.agent = {
  looks: true,
  inPlace: true,
  heading: () => PLAN ? PLAN.agent.name : name,
  go: "儲存",
  working: "儲存中…",
  cannot: "現在打不開這個 agent",

  // After F5 the plan of the press counts, and not the one of now: the save can be half done.
  prepare(plan, before){
    if (before.request && before.plan) PLAN = before.plan;
    form = makeSettings(PLAN.agent, before.request && before.changes || {});
  },

  // failure: a save that did not work. The ticks of the student stay.
  open(failure = null){
    const a = PLAN.agent, close = button("關閉", askClose);
    const go = form && button(failure && failure.retry ? "再試一次" : "儲存", () => this.save(), "main");
    const hint = () => working ? this.working : form && form.changed() ? form.lacks() || "有修改，還沒儲存" : SAID ? SAID.text : "";
    const draw = () => {
      document.getElementById("hint").textContent = hint();
      go.disabled = working || !form.changed() || !!form.lacks();
    };
    const bad = failure || SAID && SAID.bad && {message: SAID.bad, details: SAID.details};
    const notes = !failure && SAID && SAID.notes || [];
    show(a.name, [agentTexts(a), agentPages(a), ...(a.mine.length ? [el("div", {class: "mine"}, ...a.mine.map(one => agentButton(one)))] : [])],
         [close, ...(go ? [go] : [])], {hint: hint(), layout: (head, parts, foot) => {
        const noteLine = note => el("p", {class: "note", role: "status"}, note);
        const told = [...(a.unknown_save ? [noteLine(a.unknown_save)] : []), ...(bad && !working ? [failedBox(bad)] : []), ...notes.map(noteLine)];
        const left = el("div", {class: "scroll left"}, ...head, ...parts, ...(a.type === null ? told : []));
        return [a.type === null ? left
          : el("div", {class: "cols"}, left, el("div", {class: "scroll right"}, ...told, ...agentInside(a))), foot];
      }});
    if (form){
      form.onType = draw;
      draw();
    }
    if (working) for (const one of WIN.querySelectorAll("button")) one.disabled = true;
  },

  save(then = null){
    SAID = null;
    THEN = then;
    send({choice: "save", changes: form.changes()});
  },

  // The student wants to go away with changes that are not saved. After 儲存 it goes on only when everything is saved.
  leaving(then){
    asking = true;
    const back = button("回去繼續改", goBack), choose = (label, run, kind) => button(label, () => { asking = false; run(); }, kind);
    show("還沒有儲存", [el("p", {}, `你改了「${PLAN.agent.name}」的設定，還沒有儲存。${form.lacks() ? `${form.lacks()}，所以現在不能儲存。` : ""}`)],
         [back, choose("不要儲存", then), ...(form.lacks() ? [] : [choose("儲存", () => this.save(then), "main")])], {focus: back, role: "alertdialog"});
  },

  goOn(){
    const then = THEN;
    THEN = null;
    then ? then() : this.open();
  },

  // The save ended. When the platform has other settings now, the window needs them, and the light too.
  async after(result){
    if (result.plan) return this.moved(result.plan, true);
    if (result.ok && THEN && !(result.notes || []).length) return this.goOn();
    THEN = null;
    const isBack = ["put_back", "stuck"].includes(result.code);
    if (!result.ok && !isBack) return this.open(result);
    working = true;
    const plan = await askPlan(DO, FILE);
    working = false;
    sessionStorage.removeItem(KEEP);
    request = null;
    SAID = result.ok ? {text: "存好了。", notes: result.notes} : {text: result.code === "put_back" ? "沒有儲存" : "", bad: result.message, details: result.details};
    form = null;
    if (plan.ok) PLAN = plan;
    else if (result.ok) return showFailure({...plan, message: `存好了，但是現在讀不到它。${plan.message}`}, startAgain);
    form = makeSettings(PLAN.agent);
    this.open();
  },

  // Somebody changed the tools or the model after the window opened, also at another place than the student. Nothing is sent
  // until the student chooses. isSure: the backend said it. Else the window was only open too long, and it looks here first.
  // unknown_save: what is missing after a save whose end nobody knows (agent_save.py). The student must read it before the
  // window saves or goes away. Then nobody knows who changed something, so the window does not say it either.
  moved(plan, isSure = false){
    const next = makeSettings(plan.agent), note = plan.agent.unknown_save;
    const mine = form ? form.changes() : {}, before = form ? form.start() : {};
    const {possible, gone} = sortChanges(next, mine);
    const cannot = Object.keys(gone).length ? `現在不能這樣改了，所以沒有儲存：${form.tell(gone)}。` : "";
    const use = said => {
      PLAN = plan;
      form = next;
      SAID = said;
      sessionStorage.removeItem(KEEP);
      request = null;
    };
    const again = () => {   // the new plan, with all that is still possible
      use(null);
      if (form) form.take(possible);
    };
    const stay = () => {   // the student must read it first, and saves the rest with one more press
      again();
      if (cannot) SAID = {text: "", bad: cannot + (form && form.changed() ? "其他改的還沒有儲存，請再按一次「儲存」。" : "")};
      THEN = null;
      this.open();
    };
    const sendIt = () => {
      again();
      this.save(THEN);
    };
    const isThere = !next || !next.sides(possible).length;   // the platform has it already
    const isChanged = isSure || !!next && next.sides({}, before).length > 0;
    const mustChoose = isChanged && !isThere;
    if (!mustChoose && cannot) return stay();
    if (!mustChoose && isThere){
      if (note) THEN = null;
      use({text: `${whereItIs(plan)}已經是這樣了。`});
      return this.goOn();
    }
    if (!mustChoose) return note ? stay() : sendIt();
    const sides = next.sides(possible, before);
    const back = button("回去繼續改", () => { THEN = null; this.open(); });
    const side = (title, parts) => el("div", {class: "side", tabindex: "0", role: "group", "aria-label": title}, el("b", {}, title), ...parts);
    show(note ? `${whereItIs(plan)}的設定變了` : "剛剛有人改過", [
      el("p", {}, `你打開以後，${note ? `「${PLAN.agent.name}」的設定變了` : `有人改了「${PLAN.agent.name}」`}。要用哪一種？現在還沒有儲存。`),
      ...(note ? [el("p", {}, note)] : []),
      ...(cannot ? [el("p", {}, cannot)] : []),
      el("div", {class: "two"}, side("你改的", sides.flatMap(one => one[0])), side(`${whereItIs(plan)}的`, sides.flatMap(one => one[1])))],
      [back, button(`用${whereItIs(plan)}的`, () => { use({text: `已經用${whereItIs(plan)}的設定。`}); this.goOn(); }),
       button("用我改的", cannot ? stay : sendIt, "main")], {focus: back, wide: true});
  },

  done(){ startAgain(); },   // after F5, when nobody can read the agent any more
};

// The student goes to another window. Changes that are not saved would be lost, so the window asks first.
const goFrom = then => form && form.changed() ? WINDOWS.agent.leaving(then) : then();
const agentButton = ({text, ask}, look = "ghost") =>
  button(text, () => goFrom(() => openOther(ask)), `${look} small${ask.do === "delete" ? " del" : ""}`);

function agentTexts(a){
  const [look, say] = AGENT_LIGHTS[a.agent_state] || [null, "現在讀不到它"];
  const state = el("p", {class: "state"},
    ...(look ? [el("span", {class: `light ${look}`, "aria-hidden": "true"}, el("i"))] : []), el("b", {}, say),
    ...(a.type !== null && a.agent_id !== null ? [el("span", {class: "meta"}, `編號 ${a.agent_id}`)] : []));
  const box = (look, texts, ...buttons) => el("div", {class: `trouble ${look}`}, el("p", {}, ...texts), ...buttons);
  // An agent that is not healthy is red because of that, so what the list says about it is not the reason.
  const isReason = a.agent_state === "failed" && !a.unhealthy;
  return el("div", {}, state,
    ...(a.purpose ? [el("p", {}, a.purpose)] : []),
    ...(look ? [] : [box("wait", [NOT_READ], button("再試一次", () => goFrom(startAgain), "ghost small"))]),
    ...(a.unhealthy ? [box("bad", [a.unhealthy],
      ...(a.fix && form ? [button(a.fix.text, () => form.parts.model.focus(a.fix.what), "small")] : []))] : []),
    ...(a.next ? [box(isReason ? "bad" : "wait", [...(a.next.label ? [el("b", {}, a.next.label), "　"] : []), a.next.text],
      ...a.next.buttons.map((one, n) => agentButton(one, n ? "ghost" : "")),
      ...(a.to_copy ? [copyButton("複製給 Coding Agent", a.to_copy)] : []))] : []),
    ...[...a.notes, a.about].filter(Boolean).map(text => el("p", {}, text)),
    ...(a.rename ? [box("wait", [a.rename.text], copyButton("複製給 Coding Agent 的話", a.rename.say))] : []),
    ...details(a.details));
}

function agentPages(a){
  const titles = pages => pages.map(page => page.title).join("、");
  const lines = [
    ...(a.pages.length ? [titles(a.pages)] : []),
    ...(a.unnamed_pages.length ? [`沒有寫名字，現在問的是它：${titles(a.unnamed_pages)}`] : []),
    ...(a.maybe_pages.length ? [`可能也用到：${titles(a.maybe_pages)}`] : []),
    ...a.unloaded_files.map(file => `${file} 寫了它的名字，但是沒有網頁載入它。`)];
  const said = el("div", {role: "status"});
  // The Coding Agent changes the page, so the student gets a text for it.
  const use = async () => {
    const copied = await copyText(a.use_text);
    said.replaceChildren(el("div", {class: "msgline okm"}, copied ? "複製好了，請貼給 Coding Agent：" : "請複製這句話，貼給 Coding Agent："),
      el("div", {class: "say-this"}, a.use_text));
  };
  return el("div", {class: "part"}, el("h2", {}, "用在哪幾頁"),
    ...(lines.length ? lines : ["還沒有網頁用到"]).map(line => el("p", {}, line)),
    ...(a.use_text ? [button("讓網頁用它", use, "ghost small"), said] : []));
}

// The right side. Each setting of an agent has its own title.
function agentInside(a){
  const settings = form ? form.elements : Object.values(SETTINGS).map(make => make(a)).filter(Boolean).map(part => part.element);
  if (!a.members) return a.type === "llm" ? settings : [el("p", {}, "這裡看不到它裡面有哪些 agent。請到 Agent Builder 看。")];
  return [...settings, el("div", {class: "part"}, el("h2", {}, "裡面的 agent"), el("p", {}, "它由幾個 agent 組成。按名字，就會打開那一個。"),
    el("div", {class: "members"}, ...a.members.map(one =>
      agentButton({text: one.name, ask: {do: "agent", agent_id: one.agent_id, name: one.name}}))))];
}
