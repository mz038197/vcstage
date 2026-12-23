// The window of one agent (VC-503). On the left: who it is, how it is, and which pages use it. On the right: what is in it.
// plan.agent comes from shell/agent_details.py. Each button of it has the address of its own window, which opens in this
// frame. Something that is not in the Space has no right side (agent.type is null).
const AGENT_LIGHTS = {ok: ["good lit", "正常"], failed: ["red", "失敗"], not_ready: ["gray", "還沒好"]};
const NOT_READ = "VCStage 現在讀不到它，所以不知道它好不好。請等一下再試一次。";

WINDOWS.agent = {
  looks: true,
  heading: () => PLAN.agent.name,
  go: "", working: "",
  cannot: "現在打不開這個 agent",

  open(){
    const a = PLAN.agent, close = button("關閉", askClose);
    show(a.name, [agentTexts(a), agentPages(a), ...(a.mine.length ? [el("div", {class: "mine"}, ...a.mine.map(one => agentButton(one)))] : [])], [close], {
      layout: (head, parts, foot) => {
        const left = el("div", {class: "scroll left"}, ...head, ...parts);
        return [a.type === null ? left : el("div", {class: "cols"}, left, el("div", {class: "scroll right"}, ...agentInside(a))), foot];
      }});
  },
};

const agentButton = ({text, ask}, look = "ghost") => button(text, () => openOther(ask), `${look} small${ask.do === "delete" ? " del" : ""}`);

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
    ...(look ? [] : [box("wait", [NOT_READ], button("再試一次", startAgain, "ghost small"))]),
    ...(a.unhealthy ? [box("bad", [a.unhealthy])] : []),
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

// The right side. The tools and the model of an agent come here, each with its own title.
function agentInside(a){
  if (!a.members) return [el("p", {}, a.type === "llm" ? "工具和模型，請到 Agent Builder 看。" : "這裡看不到它裡面有哪些 agent。請到 Agent Builder 看。")];
  return [el("div", {class: "part"}, el("h2", {}, "裡面的 agent"), el("p", {}, "它由幾個 agent 組成。按名字，就會打開那一個。"),
    el("div", {class: "members"}, ...a.members.map(one =>
      agentButton({text: one.name, ask: {do: "agent", agent_id: one.agent_id, name: one.name}}))))];
}
