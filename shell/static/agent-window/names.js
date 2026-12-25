// The names of the agents: 改名, a name that another agent has, and two agents with the same name
// (docs/design/make-agent.md, sections 7.4 and 7.8). The titles and the names are of other people: only el() shows them.
//   plan.names      the names that a page can write for this agent, the one of now first: {name, pages, maybe}
//   plan.unclear    the pages that do not say their agent
//   plan.in_space   the other agents of the Space: {name, agent_id, app_id}
//   plan.number     the number of this agent, when another one has the same name

const titled = (pages, start) => `${start(pages.length)}：${pages.join("、")}。`;
const numberText = one => one.agent_id === null ? "" : `編號 ${one.agent_id}`;

// 「海盜店長」, with the number when there are two of them.
const called = () => `「${name}」${PLAN && PLAN.number && PLAN.name === name ? `（編號 ${PLAN.number}）` : ""}`;

// Which pages still write the old name when the agent gets the name wanted. "" when there is nothing to change.
function renameText(plan, wanted){
  const names = plan.names || [];
  if (!wanted || !names.length || names[0].name === wanted) return "";
  const old = names.filter(one => one.name !== wanted), all = key => [...new Set(old.flatMap(one => one[key]))];
  const pages = all("pages"), maybe = all("maybe").filter(page => !pages.includes(page));
  const others = (plan.unclear || []).filter(page => !pages.includes(page));
  const later = inPeas(plan) ? "儲存後，那些網頁也要改成新名字。" : "儲存後舊名字暫時還能用。";
  if (pages.length) return titled(pages, n => `有 ${n} 頁還寫著舊名字`) + later + (others.length ? titled(others, n => `另外有 ${n} 頁看不出來`) : "");
  return maybe.length ? titled(maybe, n => `有 ${n} 頁看不出來，可能還寫著舊名字`) + later : "";
}

const sameInSpace = (plan, wanted) => wanted ? (plan.in_space || []).filter(one => one.name === wanted) : [];

function sameText(same){
  const numbers = same.map(one => one.agent_id).filter(number => number !== null).join("、");
  return `這個 Space 已經有「${same[0].name}」${numbers ? `（編號 ${numbers}）` : ""}。`;
}

const whichOne = one => one.agent_id === null ? {app_id: one.app_id} : {agent_id: one.agent_id};

// After the work: the pages that still have the old name, and what the student gives to the Coding Agent.
function renameParts(result){
  if (!result.rename) return {parts: [], buttons: []};
  let backAgain;
  const copy = button("複製這句話", async () => {
    const copied = await copyText(result.rename.say);
    clearTimeout(backAgain);   // of the click before
    copy.textContent = copied ? "已複製" : "複製不了，請自己選取文字";
    backAgain = setTimeout(() => { copy.textContent = "複製這句話"; }, 2000);
  }, "main");
  return {parts: [el("p", {}, result.rename.text), el("p", {class: "say"}, result.rename.say)], buttons: [copy]};
}

// The question before a name goes to another agent. plan: title, text, buttons {text, choice, agent_id, app_id}.
// Nothing changed yet. 取消 goes back to the window from before, and all the words are still there.
let BEFORE = null;   // {plan, window} of that window; null when the question came first

WINDOWS.ask = {
  heading: () => PLAN && PLAN.title || `「${name}」`,
  get go(){ return PLAN && PLAN.buttons ? PLAN.buttons.at(-1).text : "繼續"; },
  working: "正在處理…",
  cannot: "現在不能繼續",
  noForm: true,

  // plan comes in the answer to a press, so the window of that press is still there.
  put(plan){
    BEFORE = PLAN ? {plan: PLAN, window: current} : null;
    PLAN = plan;
    current = this;
    this.open(null);
  },

  takeBack(){
    if (!BEFORE) return false;
    ({plan: PLAN, window: current} = BEFORE);
    BEFORE = null;
    return true;
  },

  open(failure){
    if (failure && this.takeBack()) return current.open(failure);
    const cancel = button("取消", askClose);
    show(PLAN.title, [main(PLAN.text), ...(failure ? [failedBox(failure)] : [])], [cancel, ...PLAN.buttons.map((one, i) =>
      button(one.text, () => send({choice: one.choice, ...(one.choice === "use" ? whichOne(one) : {})}),
             i === PLAN.buttons.length - 1 ? "main" : "ghost"))], {focus: cancel});
  },

  cancel(){
    if (this.takeBack()) current.open(null);
    else leave();
  },

  done(result){
    const from = result.file === null ? WINDOWS.choose : BEFORE ? BEFORE.window : result.kind === "make" ? WINDOWS.create : WINDOWS.edit;
    from.done(result);
  },
};
